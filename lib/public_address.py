"""Whether an address may be asked by a script that follows links from other people's pages: http(s), a host name
(never an IP written out) and every address it resolves to on the public internet. Python 3.9+, standard library
only.

The check and the request resolve the name separately, so a name that changes between the two is not caught.
"""
import ipaddress
import re
import socket
from urllib.parse import urlsplit


def public_addresses(host, port):
    """The addresses of a host name when all are on the public internet; [] otherwise, and for an IP written out."""
    if ":" in host or re.fullmatch(r"0x[0-9a-f]*|\d+", host.rstrip(".").split(".")[-1]):
        return []
    try:
        found = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError):
        return []
    out = []
    for *_, address in found:
        ip = ipaddress.ip_address(address[0].split("%")[0])
        ip = getattr(ip, "ipv4_mapped", None) or ip
        if not ip.is_global or ip.is_multicast:
            return []
        out.append(str(ip))
    return list(dict.fromkeys(out))


def resolves(url):
    """Whether the address's host name is found at all: a DNS failure says nothing about where it leads."""
    try:
        return bool(socket.getaddrinfo(urlsplit(url).hostname, None))
    except (OSError, UnicodeError, ValueError):
        return False


def public(url):
    try:
        parts = urlsplit(url)
        host = (parts.hostname or "").encode("idna").decode("ascii")
        port = parts.port or (443 if parts.scheme == "https" else 80)
    except (ValueError, UnicodeError):
        return False
    if parts.scheme not in ("http", "https") or "@" in parts.netloc or not re.fullmatch(r"[a-z0-9_.-]+", host):
        return False
    return bool(public_addresses(host, port))
