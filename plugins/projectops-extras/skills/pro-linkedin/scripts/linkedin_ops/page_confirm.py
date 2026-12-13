"""Proof that a press did something. browser.py appends this file to page_engine.py, so both run as one script"""


def evidence_count(page, plan: dict) -> int:
    success = plan["success"]
    wanted = normalize(plan["values"][success["param"]])[:EVIDENCE_CHARS]
    selectors = ", ".join(success.get("selectors", [])) or None
    return page.evaluate(EVIDENCE_SCRIPT, [selectors, wanted])


def listed_count(page, plan: dict) -> int:
    """Lines equal to the entry's name on the list page, read in a separate tab so the form stays as it is"""
    other = page.context.new_page()
    try:
        other.goto(plan["base"] + plan["success"]["url"], wait_until="domcontentloaded")
        other.wait_for_timeout(1500)
        check_login(other)
        wanted = normalize(plan["values"][plan["success"]["param"]])
        return [line.strip() for line in other.inner_text("body").splitlines()].count(wanted)
    finally:
        other.close()


def form_shows_values(page, plan: dict) -> bool:
    """Open the edit form again in a separate tab and compare every changed box"""
    steps = [s for s in plan["steps"] if s["do"] in ("fill", "select") and s.get("param") in kept_fields(plan)]
    if not steps:
        return False
    other = page.context.new_page()
    try:
        other.goto(plan["base"] + plan["url"], wait_until="domcontentloaded")
        check_login(other)
        for step in steps:
            element, _ = find_one(other, step)
            if normalize(read_value(element)) != normalize(plan["values"][step["param"]]):
                return False
        return True
    finally:
        other.close()


def wait_for_confirmation(page, plan: dict, before: int) -> bool:
    """Only new, visible proof counts. Anything unclear is reported as unconfirmed"""
    kind = plan["success"]["kind"]
    if kind == "manual":
        page.wait_for_timeout(3000)
        return False
    started = time.time()
    while time.time() - started < SUCCESS_WAIT_SECONDS:
        page.wait_for_timeout(1500)
        check_login(page)
        is_form_open = bool(visible(page.locator(DIALOG_SELECTOR)))
        if kind == "new_text":
            editors = page.locator(f"[{FIELD_ATTRIBUTE}='{plan['editor_param']}']")
            is_box_clear = not (editors.count() and editors.first.is_visible() and normalize(read_value(editors.first)))
            if is_box_clear and evidence_count(page, plan) > before:
                return True
        elif not is_form_open or time.time() - started > 8:
            if kind == "listed" and listed_count(page, plan) > before:
                return True
            if kind == "form_shows" and not is_form_open and form_shows_values(page, plan):
                return True
    return False
