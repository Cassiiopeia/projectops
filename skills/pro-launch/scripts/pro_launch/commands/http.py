"""`http` — a single HTTP request."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from common.access import load_access
from common.http import request as http_request

from pro_launch.registry import Command
from pro_launch.runtime.context import project_root
from pro_launch.runtime.creds import load_cred
from pro_launch.runtime.output import out, set_area, set_target, use_access


DEFAULT_USER_AGENT = "projectops-launch-http/1"


def cmd_http(args) -> int:
    """One HTTP request. A bare path is appended to access's base_url — the caller judges the result."""
    set_area("server", project_root(args))
    root = project_root(args)
    url = args.url
    if not re.match(r"https?://", url):
        # A bare path is appended to the recorded base_url. Never guessed from code.
        bu = load_access(root).get("base_url")
        base = bu.get("url") if isinstance(bu, dict) else bu
        if not base:
            return out({"ok": False, "code": "base_url_required",
                        "error": f"'{url}' is not a full URL and no base_url is recorded",
                        "next": "access set --key base_url --json '{\"url\":\"http://...\"}'"})
        url = base.rstrip("/") + "/" + url.lstrip("/")
        use_access(root, "base_url")
    set_target(url=url, root=root, area="server")

    # Own User-Agent: bot filters (Cloudflare error 1010) refuse the default Python-urllib one. --header wins
    headers = {"Accept": "application/json", "User-Agent": DEFAULT_USER_AGENT}
    cred, err = load_cred(getattr(args, "cred", None))
    if err:
        return out(err)
    if cred:
        # Build Authorization from the saved token or account (an explicit --header wins)
        if cred.get("token"):
            headers["Authorization"] = f"Bearer {cred['token']}"
        elif cred.get("username") and cred.get("password"):
            import base64
            headers["Authorization"] = "Basic " + base64.b64encode(
                f"{cred['username']}:{cred['password']}".encode()).decode()
    for h in args.header or []:
        if ":" not in h:
            return out({"ok": False, "code": "bad_header",
                        "error": f"Header '{h}' must be in 'Name: value' form"})
        k, v = h.split(":", 1)
        headers[k.strip()] = v.strip()
    data = None
    if args.data is not None:
        if args.data.startswith("@"):
            data_f = Path(args.data[1:])
            if not data_f.is_file():
                return out({"ok": False, "code": "data_file_not_found",
                            "error": f"--data file not found: {data_f}",
                            "next": "Check the path after @ (if the body itself starts with @, put it in a file and pass @file)"})
            text = data_f.read_text(encoding="utf-8")
        else:
            text = args.data
        data = text.encode("utf-8")
        try:
            json.loads(text)
            headers.setdefault("Content-Type", "application/json")
        except json.JSONDecodeError:  # body is not JSON: no default Content-Type is added
            pass

    r = http_request(args.method.upper(), url, headers, data, timeout=args.timeout)
    raw = r.pop("raw", None)
    if not r["ok"]:
        return out(r)
    saved = None
    if args.save:
        run_dir = os.environ.get("RUN_DIR")
        target = Path(args.save) if (os.sep in args.save or "/" in args.save or not run_dir) \
            else Path(run_dir) / "http" / args.save
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(raw or b"")
        saved = str(target)
    ok = args.expect_status is None or r["status"] == args.expect_status
    return out({
        "ok": ok, "code": "ok" if ok else "unexpected_status",
        "method": args.method.upper(), "url": url, "status": r["status"],
        # Request header values are not echoed back — Authorization would end up in the record
        "request_headers": sorted(headers),
        "headers": r["headers"], "json": r["json"], "text": r["text"],
        "elapsed_ms": r["elapsed_ms"], "saved": saved,
        "summary": f"{args.method.upper()} {url} → {r['status']} ({r['elapsed_ms']}ms)",
    })


def configure_http(p) -> None:
    p.add_argument("--method", default="GET")
    p.add_argument("--url", required=True, help="Full URL or a path (appended to the base_url in access)")
    p.add_argument("--header", action="append", default=None, help="'Name: value' — repeatable")
    p.add_argument("--cred", default=None, help="Build Authorization from a saved token or account (cred list)")
    p.add_argument("--data", default=None, help="Body. @file reads a file")
    p.add_argument("--save", default=None, help="Save the response body (a bare name goes under $RUN_DIR/http/)")
    p.add_argument("--expect-status", type=int, default=None, help="ok:false if it differs")
    p.add_argument("--timeout", type=int, default=30)
    p.add_argument("--root", default=".")


COMMANDS = [
    Command(name="http", help="Single HTTP request", run=cmd_http,
            configure=configure_http),
]
