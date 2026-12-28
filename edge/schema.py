from dataclasses import dataclass, field


@dataclass
class ProxyConfig:
    hysteria2_port: int = 61145
    mieru_port: int = 19198
    traffic: int = 100
    ipv4_sub: bool = True
    ipv6_sub: bool = False
    # only register the -warp subscription entries (plain path left for manual use);
    # useful when the plain egress path is billed separately (e.g. GCP CDN Interconnect)
    warp_only_sub: bool = False
    # xhttp (no TLS) inbound, typically fronted by Cloudflare; 0 = disabled
    xhttp_port: int = 0
    xhttp_path: str = "xhttp"
    xhttp_domain: str = ""  # public domain (CF-fronted) for subscription
    xhttp_mode: str = "packet-up"
    v2_uuid: str = ""
    warp_uuid: str = ""
    sub_server: str = ""
    reg_password: str = ""
    # WARP (MASQUE h2) outbound for the "warp" user; empty = no WARP
    warp_private_key: str = ""  # ECDSA private key, base64 (usque config.json)
    warp_public_key: str = ""   # CF endpoint public key, base64 (PEM stripped)
    warp_ipv4: str = "172.16.0.2"
    warp_ipv6: str = ""


@dataclass
class MiscConfig:
    domain: str = ""
    endpoint: str = ""
    sub_admin_password: str = ""
    sub_reg_password: str = ""
    tgbot_token: str = ""
    tgbot_chat_id: str = ""
    tgbot_push_key: str = ""
    tgbot_self_url: str = ""
    tgbot_secret_token: str = ""
    tgrss_token: str = ""
    tgrss_manager: str = ""
    extra_proxies: str = ""


@dataclass
class DN42Peer:
    asn: int = 0
    listen_port: int = 0
    private_key: str = ""
    public_key: str = ""
    endpoint: str = ""
    ipv6_local: str = ""
    ipv6_remote: str = ""
    ipv4_local: str = ""
    ipv4_remote: str = ""
    mtu: int | None = None


@dataclass
class DNetConfig:
    ip: str = ""
    netmask: str = ""
    cidr: str = ""
    external_interface: str = "eth0"


@dataclass
class IBGPPeer:
    name: str = ""
    id: int = 0
    endpoint: str = ""
    ipv6: str = ""
    private_key: str = ""
    public_key: str = ""


@dataclass
class DN42Config:
    asn: int = 0
    ipv4_addresses: list[str] = field(default_factory=list)
    ipv4_dnet_address: str = ""
    ipv4_networks: list[str] = field(default_factory=list)
    ipv6_addresses: list[str] = field(default_factory=list)
    ipv6_networks: list[str] = field(default_factory=list)
    private_key: str = ""
    ebgp_peers: dict[str, DN42Peer] = field(default_factory=dict)
    dnet: DNetConfig | None = None
    ibgp_peers: list[IBGPPeer] = field(default_factory=list)


@dataclass
class TorRelayConfig:
    nickname: str = ""
    contact_info: str = ""
    monthly_limit_gb: int = 750


@dataclass
class TrafficLimitConfig:
    # poweroff once vnstat's current-month rx+tx reaches this many GB; 0 = disabled
    monthly_limit_gb: int = 0


@dataclass
class HostData:
    ssh_hostname: str = ""
    ssh_port: int = 22
    ssh_user: str = "root"

    push_endpoint: str | None = None
    loki_endpoint: str | None = None

    proxy: ProxyConfig | None = None
    misc: MiscConfig | None = None
    dn42: DN42Config | None = None
    tor_relay: TorRelayConfig | None = None
    traffic_limit: TrafficLimitConfig | None = None
    frps_token: str | None = None
