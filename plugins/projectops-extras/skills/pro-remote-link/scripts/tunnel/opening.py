"""Open a quick tunnel to a local port: reuse the live one > get cloudflared (with consent) > start > wait until it answers"""
from __future__ import annotations

import time
from typing import Callable

from . import cloudflared, probe, processes, state

# Time to wait for the new tunnel address to respond (seconds)
ANSWER_WAIT_SECONDS = 60


def _wait_answer(url: str, path: str) -> dict:
    deadline = time.time() + ANSWER_WAIT_SECONDS
    result = probe.check(url, path)
    while not result["answers"] and time.time() < deadline:
        time.sleep(2)
        result = probe.check(url, path)
    return result


def stop_port(port: int) -> list[int]:
    """Stop every quick tunnel for this port and drop its record"""
    stopped = [tunnel["pid"] for tunnel in processes.quick_tunnels()
               if tunnel["port"] == port and processes.stop(tunnel["pid"])]
    state.forget_tunnel(port)
    return stopped


def open_tunnel(port: int, path: str = "/", is_fresh: bool = False, install_answer: str | None = None,
                on_url: Callable[[str], None] | None = None) -> dict:
    """{"url", "pid", "is_reused", "answers", ...} or a failure with code. on_url runs before the address is checked"""
    ready = cloudflared.ensure(install_answer)
    # Alive and responding > reuse as is
    saved = processes.live_tunnel(port)
    if saved and not is_fresh:
        if on_url:
            on_url(saved["url"])
        result = probe.check(saved["url"], path)
        if result["answers"]:
            return {"url": saved["url"], "port": port, "pid": saved["pid"], "is_reused": True, **result,
                    "summary": f"reused live tunnel {saved['url']}"}
    if "binary" not in ready:
        return ready
    # Clean up dead or old tunnels on the same port > start a new one
    stopped = stop_port(port)
    log_path = state.log_path_for(port)
    pid = processes.start(ready["binary"], port, log_path)
    url = processes.wait_for_url(log_path, pid)
    if not url:
        processes.stop(pid)   # Not recorded yet: nothing else could ever close it
    if not url and cloudflared.is_rate_limited(log_path):
        return {"ok": False, "code": "rate_limited", "pid": pid, "log": str(log_path),
                "summary": "Cloudflare refused a new quick tunnel for now (HTTP 429: too many asked for in a short time)",
                "next": "wait a few minutes, then run again once; do not retry in a loop"}
    if not url:
        return {"ok": False, "code": "no_tunnel_url", "pid": pid, "log": str(log_path),
                "summary": "cloudflared started but printed no trycloudflare address",
                "next": f"read {log_path}; check the network, then run again"}
    state.remember_tunnel(port, pid, url, log_path)
    if on_url:
        on_url(url)
    result = _wait_answer(url, path)
    return {"url": url, "port": port, "pid": pid, "is_reused": False, "stopped_pids": stopped,
            "installed_cloudflared": ready["installed"], **result,
            "ok": result["answers"], "code": "ok" if result["answers"] else "not_answering",
            "summary": f"opened {url}" + ("" if result["local_dns_ready"] else " (this computer's DNS may lag; other devices are fine)"),
            "next": None if result["answers"] else "run again in a minute"}
