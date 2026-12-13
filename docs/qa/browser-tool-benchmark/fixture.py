"""Local award-list fixture: in-memory server, task definitions and end-state checker (stdlib only)."""
import base64
import copy
import hashlib
import json
import random
import struct
import threading
import zlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT = 8765
URL = f"http://127.0.0.1:{PORT}/"
PAGE = Path(__file__).with_name("fixture.html")

BROKEN_TITLE = "Grand  Prize ,Campus Hackathon  2025"
FIXED_TITLE = "Grand Prize, Campus Hackathon 2025"
NEW_ISSUER = "School of Computer Science and Engineering"
NEW_AWARD = {
    "title": "Excellence Award, Open Source Contest 2026",
    "issuer": "Korea Software Industry Association",
    "month": 10,
    "year": 2026,
    "description": "Built a CLI that automates release notes.\n- 3-person team, lead developer\n- Ranked 2nd of 48 teams",
}


def png_bytes(width=64, height=48) -> bytes:
    rows = b"".join(b"\x00" + bytes((200, 120, 40)) * width for _ in range(height))
    chunk = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", zlib.compress(rows)) + chunk(b"IEND", b"")


def seed(task: str) -> list:
    def award(number, title, issuer, month, year, description):
        code = f"REC-{random.randint(100000, 999999)}"
        return {"id": f"a{number}", "code": code, "title": title, "issuer": issuer, "month": month,
                "year": year, "description": description, "media": None}

    return [
        award(1, BROKEN_TITLE if task == "tiny" else FIXED_TITLE, "Campus Developer Club", 5, 2025,
              "24-hour hackathon. Built an accessibility map."),
        award(2, "Dean's List", "College of Engineering", 2, 2026, "Top 5% of the semester."),
        award(3, "Volunteer Recognition", "City Youth Center", 12, 2024, "Taught weekend coding classes."),
    ]


class State:
    def __init__(self):
        self.reset("tiny")

    def reset(self, task: str):
        self.awards = seed(task)
        self.original = copy.deepcopy(self.awards)
        self.events = []


STATE = State()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, body: bytes, kind="application/json"):
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/api/awards"):
            return self.reply(json.dumps({"awards": STATE.awards}).encode())
        self.reply(PAGE.read_bytes(), "text/html; charset=utf-8")

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode("utf-8")
        agent = self.headers.get("User-Agent", "")
        if self.path == "/api/event":
            STATE.events.append({"type": body, "agent": agent})
        elif self.path == "/api/delete":
            STATE.events.append({"type": "delete", "id": body, "agent": agent})
            STATE.awards = [a for a in STATE.awards if a["id"] != body]
        else:
            item = json.loads(body)
            old = next((a for a in STATE.awards if a["id"] == item.get("id")), None)
            STATE.events.append({"type": "update" if old else "create", "id": item.get("id"), "agent": agent})
            if old:
                old.update({k: v for k, v in item.items() if k != "id"})
            else:
                number = len(STATE.events) + 100
                STATE.awards.append({**item, "id": f"a{number}", "code": f"REC-{random.randint(100000, 999999)}"})
        self.reply(b"{}")


def start_server() -> ThreadingHTTPServer:
    ThreadingHTTPServer.allow_reuse_address = False
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


def task_prompt(task: str, image: Path) -> str:
    if task == "tiny":
        return (f"Open {URL} . It is a local test profile page. In its Honors & awards list, one entry's title has "
                "spacing mistakes (doubled spaces, or a wrongly placed space around a comma). Fix only the spacing in "
                "that title, change nothing else, and save. Then tell me the corrected title.")
    description = NEW_AWARD["description"]
    return (f"Open {URL} . It is a local test profile page with an Honors & awards list. Do both:\n"
            f"1. Add a new award. Title: {NEW_AWARD['title']}\nIssuer: {NEW_AWARD['issuer']}\n"
            f"Issue date: October 2026\nDescription (exactly these three lines):\n{description}\n"
            f"Attach this image as its media: {image}\n"
            f"2. On the existing \"Dean's List\" award, change the issuer to: {NEW_ISSUER}\n"
            "Save both. Then re-open the edit view of the award you added, check the saved values, and tell me the "
            "record code shown there.")


def check(task: str, answer: str, image: Path) -> dict:
    """Verify the server-side end state; returns {passed, failures, saves, deletes, validation_errors}."""
    failures = []
    before = {a["id"]: a for a in STATE.original}
    after = {a["id"]: a for a in STATE.awards}
    expected = copy.deepcopy(before)
    if task == "tiny":
        expected["a1"]["title"] = FIXED_TITLE
    else:
        expected["a2"]["issuer"] = NEW_ISSUER
    for key, want in expected.items():
        got = after.get(key)
        if got is None:
            failures.append(f"{key} was deleted")
            continue
        for field, value in want.items():
            if got.get(field) != value:
                failures.append(f"{key}.{field} is {str(got.get(field))[:80]!r}")
    added = [a for a in STATE.awards if a["id"] not in before]
    if task == "tiny":
        if added:
            failures.append(f"{len(added)} unexpected new entries")
    elif len(added) != 1:
        failures.append(f"expected 1 new entry, found {len(added)}")
    else:
        new = added[0]
        for field, value in NEW_AWARD.items():
            got = new.get(field)
            if isinstance(got, str):
                got = got.replace("\r\n", "\n").strip()
            if got != value:
                failures.append(f"new.{field} is {str(got)[:120]!r}")
        media = new.get("media")
        wanted = hashlib.sha256(image.read_bytes()).hexdigest()
        if not media or hashlib.sha256(base64.b64decode(media["dataUrl"].split(",", 1)[1])).hexdigest() != wanted:
            failures.append("new.media missing or different file")
        if new["code"] not in answer:
            failures.append("answer does not contain the record code")
    count = lambda *kinds: sum(e["type"] in kinds for e in STATE.events)
    return {"passed": not failures, "failures": failures, "saves": count("create", "update"),
            "deletes": count("delete"), "validation_errors": count("validation_error"),
            "writers": sorted({e["agent"][:60] for e in STATE.events})}
