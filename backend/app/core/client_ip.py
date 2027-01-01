"""Client IP, trusting X-Forwarded-For only from configured proxies.

If the TCP peer is not in TRUSTED_PROXIES, the header is ignored: otherwise anyone could send
`X-Forwarded-For: 1.2.3.4` and dodge (or frame someone else in) every per-IP limit.
"""
import ipaddress

from fastapi import Request


def parse_trusted(value: str) -> list:
    networks = []
    for item in (value or "").split(","):
        item = item.strip()
        if item:
            networks.append(ipaddress.ip_network(item, strict=False))
    return networks


def _in(ip: str, networks: list) -> bool:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return any(addr in net for net in networks)


def client_ip(request: Request, trusted: list) -> str:
    peer = request.client.host if request.client else "unknown"
    if not trusted or not _in(peer, trusted):
        return peer
    forwarded = request.headers.get("x-forwarded-for", "")
    chain = [p.strip() for p in forwarded.split(",") if p.strip()]
    # Walk from the right: the first address that is not one of our own proxies is the client.
    for hop in reversed(chain):
        if not _in(hop, trusted):
            return hop
    return chain[0] if chain else peer
