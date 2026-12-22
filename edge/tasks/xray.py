import json
from io import StringIO

from pyinfra import host
from pyinfra.operations import files, server, systemd
from pyinfra.facts.server import Arch
from pyinfra.facts.files import File

from dacite import from_dict
from schema import HostData

d = from_dict(HostData, host.data.dict())

app_ver = "v26.3.27"
arch = host.get_fact(Arch)
arch_suffix = "arm64-v8a" if arch == "aarch64" else "64"


files.directory(
    name="Ensure /opt/xray exists",
    path="/opt/xray",
)

files.download(
    name="Download xray release",
    src=f"https://github.com/XTLS/Xray-core/releases/download/{app_ver}/Xray-linux-{arch_suffix}.zip",
    dest="/tmp/xray.zip",
)

server.shell(
    name="Extract xray",
    commands=["unzip -o /tmp/xray.zip -d /opt/xray"],
    _if=lambda: not host.get_fact(File, path="/opt/xray/xray"),
)

server.shell(
    name="Generate self-signed TLS cert",
    commands=[
        "openssl req -x509 -newkey rsa:3072 -keyout /opt/xray/server.key -out /opt/xray/server.crt -sha256 -days 3650 -nodes -subj '/CN=server'",
    ],
    _if=lambda: not host.get_fact(File, path="/opt/xray/server.key"),
)

files.file(
    name="Set TLS cert permission",
    path="/opt/xray/server.key",
    mode="644",
)

config_json = {
    "log": {"loglevel": "warning"},
    "inbounds": [
        {
            "port": d.proxy.v2_reality_port,
            "protocol": "vless",
            "settings": {
                "clients": [
                    {
                        "id": d.proxy.v2_uuid,
                        "flow": "xtls-rprx-vision"
                    }
                ] + ([{
                    "id": d.proxy.warp_uuid,
                    "flow": "xtls-rprx-vision",
                    "email": "warp@local.lan",
                }] if d.proxy.warp_uuid else []),
                "decryption": "none",
            },
            "streamSettings": {
                "network": "tcp",
                "security": "reality",
                "realitySettings": {
                    "dest": d.proxy.v2_reality_dest,
                    "serverNames": [
                        "download.fedoraproject.org"
                    ],
                    "privateKey": d.proxy.v2_reality_sk,
                    "shortIds": ["", d.proxy.v2_reality_short_id],
                },
            },
        },
        {
            "port": d.proxy.hysteria2_port,
            "protocol": "hysteria",
            "settings": {
                "version": 2,
                "clients": [
                    {
                        "auth": d.proxy.v2_uuid,
                    }
                ] + ([{
                    "auth": d.proxy.warp_uuid,
                    "email": "warp@local.lan",
                }] if d.proxy.warp_uuid else []),
            },
            "streamSettings": {
                "network": "hysteria",
                "security": "tls",
                "hysteriaSettings": {
                    "version": 2,
                    "auth": d.proxy.v2_uuid,
                },
                "tlsSettings": {
                    "serverName": "server",
                    "alpn": ["h3"],
                    "certificates": [
                        {
                            "certificateFile": "/opt/xray/server.crt",
                            "keyFile": "/opt/xray/server.key",
                        }
                    ],
                    "maxVersion": "1.3",
                    "minVersion": "1.2",
                },
            },
        },
    ],
    "outbounds": [
        {
            "protocol": "freedom",
            "settings": {}
        },
    ] + ([
        {
            "protocol": "socks",
            "tag": "warp",
            "settings": {
                "servers": [
                    {
                        "address": "127.0.0.1",
                        "port": 10800
                    }
                ]
            }
        },
    ] if d.proxy.warp_uuid else []),
    "routing": {
        "domainStrategy": "AsIs",
        "rules": ([
            {
                "user": ["warp@local.lan"],
                "outboundTag": "warp"
            }
        ] if d.proxy.warp_uuid else [])
    }
}

if d.proxy.xhttp_port:
    config_json["inbounds"].append({
        "port": d.proxy.xhttp_port,
        "protocol": "vless",
        "settings": {
            "clients": [
                {
                    "id": d.proxy.v2_uuid,
                }
            ] + ([{
                "id": d.proxy.warp_uuid,
                "email": "warp@local.lan",
            }] if d.proxy.warp_uuid else []),
            "decryption": "none",
        },
        "streamSettings": {
            "network": "xhttp",
            "security": "none",
            "xhttpSettings": {
                "path": f"/{d.proxy.xhttp_path}",
            },
        },
    })


config = files.put(
    name="Put xray config",
    src=StringIO(json.dumps(config_json, indent=2) + "\n"),
    dest="/opt/xray/config.json",
)

service_content = """[Unit]
Description=Xray Service
Documentation=https://github.com/XTLS/Xray-core
After=network.target nss-lookup.target

[Service]
DynamicUser=yes
CapabilityBoundingSet=CAP_NET_ADMIN CAP_NET_BIND_SERVICE
AmbientCapabilities=CAP_NET_ADMIN CAP_NET_BIND_SERVICE
NoNewPrivileges=true
ExecStart=/opt/xray/xray run -config /opt/xray/config.json
Restart=on-failure
RestartPreventExitStatus=23

[Install]
WantedBy=multi-user.target
"""

files.put(
    name="Put xray systemd service",
    src=StringIO(service_content),
    dest="/etc/systemd/system/xray.service",
)

v4_plain = "" if d.proxy.warp_only_sub else (
    f"  curl -G '{d.proxy.sub_server}?token={d.proxy.reg_password}&id={host.name}_reality&traffic={d.proxy.traffic}' "
    f'--data-urlencode "subscription={{name: {host.name}_reality, type: vless, server: $SELF_PUBLIC_IP, port: {d.proxy.v2_reality_port}, uuid: {d.proxy.v2_uuid}, network: tcp, tls: true, udp: true, flow: xtls-rprx-vision, servername: download.fedoraproject.org, reality-opts: {{public-key: {d.proxy.v2_reality_pk}, short-id: {d.proxy.v2_reality_short_id}}}, client-fingerprint: chrome}}"\n'
    f"  curl -G '{d.proxy.sub_server}?token={d.proxy.reg_password}&id={host.name}_hy2&traffic={d.proxy.traffic}' "
    f'--data-urlencode "subscription={{name: {host.name}_hy2, type: hysteria2, server: $SELF_PUBLIC_IP, port: {d.proxy.hysteria2_port}, password: {d.proxy.v2_uuid}, skip-cert-verify: true, client-fingerprint: chrome}}"\n'
)
v4_warp = "" if not d.proxy.warp_uuid else (
    f"  curl -G '{d.proxy.sub_server}?token={d.proxy.reg_password}&id={host.name}_reality_warp&traffic={d.proxy.traffic}' "
    f'--data-urlencode "subscription={{name: {host.name}_reality_warp, type: vless, server: $SELF_PUBLIC_IP, port: {d.proxy.v2_reality_port}, uuid: {d.proxy.warp_uuid}, network: tcp, tls: true, udp: true, flow: xtls-rprx-vision, servername: download.fedoraproject.org, reality-opts: {{public-key: {d.proxy.v2_reality_pk}, short-id: {d.proxy.v2_reality_short_id}}}, client-fingerprint: chrome}}"\n'
    f"  curl -G '{d.proxy.sub_server}?token={d.proxy.reg_password}&id={host.name}_hy2_warp&traffic={d.proxy.traffic}' "
    f'--data-urlencode "subscription={{name: {host.name}_hy2_warp, type: hysteria2, server: $SELF_PUBLIC_IP, port: {d.proxy.hysteria2_port}, password: {d.proxy.warp_uuid}, skip-cert-verify: true, client-fingerprint: chrome}}"\n'
)
ipv4_register = "" if not d.proxy.ipv4_sub or not (v4_plain + v4_warp) else (
    f"SELF_PUBLIC_IP=$(dig -4 @ns1.google.com o-o.myaddr.l.google.com TXT +short | tr -d '\"')\n"
    f'if [ -n "$SELF_PUBLIC_IP" ]; then\n'
    f"{v4_plain}{v4_warp}"
    f"fi"
)

ipv6_register = ""
v6_plain = "" if d.proxy.warp_only_sub else (
    f"curl -G '{d.proxy.sub_server}?token={d.proxy.reg_password}&id={host.name}_v6_reality&traffic={d.proxy.traffic}' "
    f'--data-urlencode "subscription={{name: {host.name}_v6_reality, type: vless, server: \\"$SELF_PUBLIC_IPV6\\", port: {d.proxy.v2_reality_port}, uuid: {d.proxy.v2_uuid}, network: tcp, tls: true, udp: true, flow: xtls-rprx-vision, servername: download.fedoraproject.org, reality-opts: {{public-key: {d.proxy.v2_reality_pk}, short-id: {d.proxy.v2_reality_short_id}}}, client-fingerprint: chrome}}"\n'
    f"curl -G '{d.proxy.sub_server}?token={d.proxy.reg_password}&id={host.name}_v6_hy2&traffic={d.proxy.traffic}' "
    f'--data-urlencode "subscription={{name: {host.name}_v6_hy2, type: hysteria2, server: \\"$SELF_PUBLIC_IPV6\\", port: {d.proxy.hysteria2_port}, password: {d.proxy.v2_uuid}, skip-cert-verify: true, client-fingerprint: chrome}}"\n'
)
v6_warp = "" if not d.proxy.warp_uuid else (
    f"curl -G '{d.proxy.sub_server}?token={d.proxy.reg_password}&id={host.name}_v6_reality_warp&traffic={d.proxy.traffic}' "
    f'--data-urlencode "subscription={{name: {host.name}_v6_reality_warp, type: vless, server: \\"$SELF_PUBLIC_IPV6\\", port: {d.proxy.v2_reality_port}, uuid: {d.proxy.warp_uuid}, network: tcp, tls: true, udp: true, flow: xtls-rprx-vision, servername: download.fedoraproject.org, reality-opts: {{public-key: {d.proxy.v2_reality_pk}, short-id: {d.proxy.v2_reality_short_id}}}, client-fingerprint: chrome}}"\n'
    f"curl -G '{d.proxy.sub_server}?token={d.proxy.reg_password}&id={host.name}_v6_hy2_warp&traffic={d.proxy.traffic}' "
    f'--data-urlencode "subscription={{name: {host.name}_v6_hy2_warp, type: hysteria2, server: \\"$SELF_PUBLIC_IPV6\\", port: {d.proxy.hysteria2_port}, password: {d.proxy.warp_uuid}, skip-cert-verify: true, client-fingerprint: chrome}}"\n'
)
if d.proxy.ipv6_sub and (v6_plain + v6_warp):
    ipv6_register = (
        f"\n\nSELF_PUBLIC_IPV6=$(dig -6 @ns1.google.com o-o.myaddr.l.google.com TXT +short | tr -d '\"')\n"
        f"{v6_plain}{v6_warp}"
    )

xhttp_register = ""
if d.proxy.xhttp_port and d.proxy.xhttp_domain:
    x_plain = "" if d.proxy.warp_only_sub else (
        f"curl -G '{d.proxy.sub_server}?token={d.proxy.reg_password}&id={host.name}_xhttp&traffic={d.proxy.traffic}' "
        f'--data-urlencode "subscription={{name: {host.name}_xhttp, type: vless, server: {d.proxy.xhttp_domain}, port: 443, uuid: {d.proxy.v2_uuid}, encryption: \'\', network: xhttp, tls: true, udp: true, servername: {d.proxy.xhttp_domain}, client-fingerprint: chrome, alpn: [h2], xhttp-opts: {{path: /{d.proxy.xhttp_path}, host: {d.proxy.xhttp_domain}, mode: {d.proxy.xhttp_mode}}}}}"\n'
        # h3 must not use stream-up: HTTP/3 cannot carry it and the client hangs until timeout.
        # auto resolves to packet-up on both h2 and h3; only h2 can take stream-up.
        f"curl -G '{d.proxy.sub_server}?token={d.proxy.reg_password}&id={host.name}_xhttp_h3&traffic={d.proxy.traffic}' "
        f'--data-urlencode "subscription={{name: {host.name}_xhttp_h3, type: vless, server: {d.proxy.xhttp_domain}, port: 443, uuid: {d.proxy.v2_uuid}, encryption: \'\', network: xhttp, tls: true, udp: true, servername: {d.proxy.xhttp_domain}, client-fingerprint: chrome, alpn: [h3], xhttp-opts: {{path: /{d.proxy.xhttp_path}, host: {d.proxy.xhttp_domain}, mode: auto}}}}"\n'
    )
    x_warp = "" if not d.proxy.warp_uuid else (
        f"curl -G '{d.proxy.sub_server}?token={d.proxy.reg_password}&id={host.name}_xhttp_warp&traffic={d.proxy.traffic}' "
        f'--data-urlencode "subscription={{name: {host.name}_xhttp_warp, type: vless, server: {d.proxy.xhttp_domain}, port: 443, uuid: {d.proxy.warp_uuid}, encryption: \'\', network: xhttp, tls: true, udp: true, servername: {d.proxy.xhttp_domain}, client-fingerprint: chrome, alpn: [h2], xhttp-opts: {{path: /{d.proxy.xhttp_path}, host: {d.proxy.xhttp_domain}, mode: {d.proxy.xhttp_mode}}}}}"\n'
        f"curl -G '{d.proxy.sub_server}?token={d.proxy.reg_password}&id={host.name}_xhttp_warp_h3&traffic={d.proxy.traffic}' "
        f'--data-urlencode "subscription={{name: {host.name}_xhttp_warp_h3, type: vless, server: {d.proxy.xhttp_domain}, port: 443, uuid: {d.proxy.warp_uuid}, encryption: \'\', network: xhttp, tls: true, udp: true, servername: {d.proxy.xhttp_domain}, client-fingerprint: chrome, alpn: [h3], xhttp-opts: {{path: /{d.proxy.xhttp_path}, host: {d.proxy.xhttp_domain}, mode: auto}}}}"\n'
    )
    if x_plain + x_warp:
        xhttp_register = "\n\n" + x_plain + x_warp

register_content = f"#!/bin/bash\n{ipv4_register}{ipv6_register}{xhttp_register}\n"

files.put(
    name="Put xray register script",
    src=StringIO(register_content),
    dest="/opt/xray/register.sh",
    mode="755",
)

server.crontab(
    name="Set up xray registration cron",
    command="/opt/xray/register.sh",
    minute="*/5",
)

systemd.service(
    name="Enable and start xray",
    service="xray",
    running=True,
    enabled=True,
    daemon_reload=config.changed,
    restarted=config.changed,
)
