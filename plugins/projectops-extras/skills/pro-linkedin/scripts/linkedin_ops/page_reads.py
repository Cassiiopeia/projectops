"""Read-only collectors. browser.py appends this file to page_engine.py; only features leave the page, never text or names"""


ITEM_SCRIPT = """e => ({text: (e.querySelector('[data-testid="expandable-text-box"]') || {}).innerText || '', all: e.innerText,
  video: e.querySelectorAll('video').length, frame: e.querySelectorAll('iframe').length,
  images: [...e.querySelectorAll('img')].filter(i => i.getBoundingClientRect().width > 200).length,
  links: [...e.querySelectorAll('a[href^="http"]')].filter(a => !/linkedin\\.com/.test(a.href) || /safety\\/go/.test(a.href)).length})"""


def language_of(text: str) -> str:
    korean, latin = len(re.findall(r"[가-힣]", text)), len(re.findall(r"[A-Za-z]", text))
    if korean + latin < 10:
        return "other"
    share = korean / (korean + latin)
    return "korean" if share > 0.7 else "english" if share < 0.05 else "mixed"


def features(raw: dict, categories: dict) -> dict:
    text, lines = raw["text"], [line.strip() for line in raw["all"].splitlines() if line.strip()]
    counts = [int(line.replace(",", "")) for line in lines[-6:] if re.fullmatch(r"\d[\d,]*", line)]
    lower = text.lower()
    scores = {name: sum(word in lower for word in words) for name, words in categories.items()}
    best = max(scores, key=scores.get) if scores else None
    kind = ("video" if raw["video"] else "document" if raw["frame"] else "multi_image" if raw["images"] > 1
            else "image" if raw["images"] else "link" if raw["links"] else "text")
    return {"key": hashlib.sha256(text.encode("utf-8")).hexdigest()[:12], "language": language_of(text),
            "length": len(text), "format": kind, "has_link": bool(raw["links"]),
            "hashtags": len(re.findall(r"#\w+", text)), "emoji": len(re.findall("[\U0001F300-\U0001FAFF☀-➿]", text)),
            "has_bullets": bool(re.search(r"(?m)^\s*([-•·▶✅✔️➡️]|\d+\.)\s", text)),
            "has_question": "?" in text, "category": best if best and scores[best] else "other",
            "reactions": counts[0] if counts else 0, "comments": counts[1] if len(counts) > 1 else 0,
            "is_promoted": any(line.startswith(("Promoted", "광고")) for line in lines[:8])}


def collect(page, plan: dict) -> dict:
    """Scroll at a human pace up to the cap; one list page only"""
    page.goto(plan["base"] + plan["url"], wait_until="domcontentloaded")
    check_login(page)
    page.wait_for_timeout(5000)
    items = page.locator("[role=listitem]").filter(has=page.locator('[data-testid="expandable-text-box"]'))
    found, idle, started = {}, 0, time.time()
    while len(found) < plan["limit"] and idle < 4 and time.time() - started < plan["seconds"]:
        before = len(found)
        for index in range(items.count()):
            try:
                item = features(items.nth(index).evaluate(ITEM_SCRIPT, timeout=2000), plan["categories"])
            except Exception:  # the feed swaps items while scrolling
                continue
            if not item["is_promoted"]:
                found.setdefault(item["key"], item)
        idle = idle + 1 if len(found) == before else 0
        if items.count():
            items.nth(items.count() - 1).scroll_into_view_if_needed(timeout=3000)
        page.mouse.wheel(0, 900)
        page.wait_for_timeout(random.randint(1800, 3600))
    return {"ok": True, "items": list(found.values())[:plan["limit"]]}
