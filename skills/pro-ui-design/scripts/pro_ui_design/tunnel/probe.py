"""Address check: resolve via Cloudflare DNS (HTTPS), else local DNS > connect to that IP directly for a status code (independent of local DNS lag)"""
from __future__ import annotations

import json
import re
import socket
import ssl
import urllib.error
import urllib.parse
import urllib.request

DNS_OVER_HTTPS = "https://cloudflare-dns.com/dns-query"


def resolve_public(host: str) -> list[str]:
    query = urllib.parse.urlencode({"name": host, "type": "A"})
    request = urllib.request.Request(f"{DNS_OVER_HTTPS}?{query}", headers={"accept": "application/dns-json"})
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            answer = json.loads(response.read().decode("utf-8"))
    except (OSError, ValueError):
        return []
    return [item["data"] for item in answer.get("Answer") or [] if item.get("type") == 1 and item.get("data")]


def resolve_locally(host: str) -> list[str]:
    try:
        rows = socket.getaddrinfo(host, 443, socket.AF_INET, socket.SOCK_STREAM)
    except OSError:
        return []
    return list(dict.fromkeys(row[4][0] for row in rows))


def http_status(host: str, ip: str, path: str = "/") -> int | None:
    """Response code from connecting to ip directly with host as SNI. None on failure"""
    context = ssl.create_default_context()
    try:
        with socket.create_connection((ip, 443), timeout=10) as raw:
            with context.wrap_socket(raw, server_hostname=host) as connection:
                request = f"GET {path} HTTP/1.1\r\nHost: {host}\r\nUser-Agent: projectops-tunnel\r\nConnection: close\r\n\r\n"
                connection.sendall(request.encode("ascii"))
                status_line = connection.recv(256).decode("latin-1").split("\r\n", 1)[0]
    except (OSError, ssl.SSLError):
        return None
    parts = status_line.split()
    return int(parts[1]) if len(parts) >= 2 and parts[1].isdigit() else None


def check(url: str, path: str = "/") -> dict:
    """{answers, status, local_dns_ready}: answers means it replied with 2xx or 3xx"""
    host = urllib.parse.urlparse(url).hostname or ""
    local_addresses = resolve_locally(host)
    # Public DNS can fail where local DNS works (Python on Windows may not trust the DNS-over-HTTPS certificate chain)
    addresses = resolve_public(host) or local_addresses
    # One edge address may drop a request: try the next ones before calling it unanswered
    status = next((found for found in (http_status(host, address, path) for address in addresses) if found is not None), None)
    return {"answers": status is not None and 200 <= status < 400, "status": status,
            "local_dns_ready": bool(local_addresses)}


def local_page(port: int, path: str = "/") -> dict:
    """{status, title} from asking this computer's port directly. status None when nothing answers"""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=3) as response:
            body = response.read(16384).decode("utf-8", errors="replace")
            status = response.status
    except urllib.error.HTTPError as error:
        return {"status": error.code, "title": None}
    except OSError:
        return {"status": None, "title": None}
    match = re.search(r"<title>([^<]*)</title>", body, re.IGNORECASE)
    return {"status": status, "title": match.group(1).strip() if match else None}
