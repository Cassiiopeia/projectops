"""Runs inside the pro-launch browser (`web script`): follows recipe steps on the open page.

Every locator must match exactly one visible element; nothing is guessed. The final button is pressed only in
`submit` mode, after the marked fields are read back and match the approved values.
"""
from __future__ import annotations

import hashlib
import json
import random
import re
import time
from urllib.parse import urlsplit

FIELD_ATTRIBUTE = "data-pl-field"
UPLOAD_ATTRIBUTE = "data-pl-upload"
STAMP_ATTRIBUTE = "data-pl-draft"
PREVIEW_SELECTOR = "img[src^='blob:'], img[src^='data:'], video, canvas"
EVIDENCE_CHARS = 80
STEP_WAIT_SECONDS = 12
SUCCESS_WAIT_SECONDS = 20
LOGIN_PATHS = ("/login", "/authwall", "/checkpoint", "/uas/", "/signup")
DIALOG_SELECTOR = "[role=dialog]:visible, dialog[open]:visible"
EDITOR_SELECTOR = "[role=textbox], textarea, [contenteditable=true]"
CANDIDATES_SCRIPT = """() => [...new Set([...document.querySelectorAll(
  'button,[role=button],[role=menuitem],[role=textbox],input,textarea,select,label')]
  .filter(n => n.offsetParent !== null || getComputedStyle(n).position === 'fixed')
  .map(n => (n.getAttribute('aria-label') || n.getAttribute('placeholder') || n.innerText || '').trim().slice(0, 60))
  .filter(Boolean))].slice(0, 60)"""


# A select's own label: the text of its label without the options inside it
SELECT_NAME_SCRIPT = """(e) => {
  const texts = [e.getAttribute('aria-label') || ''];
  for (const label of e.labels || []) {
    const copy = label.cloneNode(true);
    copy.querySelectorAll('select,option').forEach(n => n.remove());
    texts.push(copy.textContent);
  }
  return texts.map(t => (t || '').trim()).filter(Boolean);
}"""


# Places where the sent text shows up outside any input box: innermost matching containers, or the whole body
EVIDENCE_SCRIPT = """([selectors, wanted]) => {
  const strip = s => (s || '').replace(/\\s+/g, '');
  const own = el => {
    const copy = el.cloneNode(true);
    copy.querySelectorAll('[contenteditable=true],textarea,input,[role=textbox],script,style,dialog,[role=dialog]')
      .forEach(n => n.remove());
    return strip(copy.textContent);
  };
  const key = strip(wanted);
  if (!selectors) return own(document.body).split(key).length - 1;
  return [...document.querySelectorAll(selectors)].filter(el => own(el).includes(key)
    && ![...el.querySelectorAll(selectors)].some(n => own(n).includes(key))).length;
}"""
# A comment's own words: without the replies nested in it and without any input box
OWN_TEXT_SCRIPT = """(el, selectors) => {
  let text = el.innerText;
  el.querySelectorAll(selectors + ',[contenteditable=true],textarea').forEach(n => {
    if (n.innerText) text = text.replace(n.innerText, '');
  });
  return text;
}"""


class StepFailed(Exception):
    def __init__(self, code: str, message: str, **details):
        super().__init__(message)
        self.code, self.details = code, details


def scope_of(page):
    """The topmost visible dialog, else the whole page"""
    dialogs = page.locator(DIALOG_SELECTOR)
    count = dialogs.count()
    return dialogs.nth(count - 1) if count else page


def names_pattern(name: str):
    """A label matches in full, ignoring a trailing required mark, ellipsis or full stop"""
    return re.compile(rf"^\s*{re.escape(name)}\s*(\*|…|\.\.\.|\.)?\s*$", re.IGNORECASE)


def visible(locator) -> list:
    return [locator.nth(i) for i in range(locator.count()) if locator.nth(i).is_visible()]


def matches(place, step: dict, pattern) -> list:
    if step.get("do") == "select":
        return [element for element in visible(place.locator("select"))
                if any(pattern.match(text) for text in element.evaluate(SELECT_NAME_SCRIPT))]
    if step.get("role") == "text":
        return visible(place.get_by_text(pattern))
    if step.get("role"):
        found = visible(place.get_by_role(step["role"], name=pattern))
        if found or step["role"] != "textbox":
            return found
        # Some editors name themselves only with a placeholder, which is not part of the accessible name
        return [element for element in visible(place.get_by_role("textbox"))
                if pattern.match(element.get_attribute("aria-placeholder") or "")]
    return visible(place.get_by_label(pattern))


def find_one(page, step: dict, wait: float = STEP_WAIT_SECONDS):
    """(element, the name that matched) — exactly one visible match for the first name that matches anything"""
    deadline = time.time() + wait
    while True:
        place = scope_of(page)
        for name in step["names"]:
            found = matches(place, step, names_pattern(name))
            if "index" in step:
                if len(found) > step["index"]:
                    return found[step["index"]], name
            elif len(found) == 1:
                return found[0], name
            elif len(found) > 1:
                raise StepFailed("ambiguous", f"{len(found)} elements are named {name!r}", step=step.get("id"))
        if time.time() > deadline:
            raise StepFailed("not_found", f"nothing named {step['names']} on the page", step=step.get("id"),
                             candidates=page.evaluate(CANDIDATES_SCRIPT))
        page.wait_for_timeout(300)


def normalize(text: str) -> str:
    """Rich editors add blank lines between paragraphs; compare without them"""
    return re.sub(r"\n\s*\n+", "\n", (text or "").replace("\xa0", " ")).strip()


def read_value(element) -> str:
    return element.evaluate("(e) => ['INPUT','TEXTAREA','SELECT'].includes(e.tagName) ? e.value : e.innerText")


def mark(element, name: str) -> None:
    element.evaluate("(e, [a, v]) => e.setAttribute(a, v)", [FIELD_ATTRIBUTE, name])


def comment_containers(page, selectors: list[str]):
    return page.locator(", ".join(selectors))


def read_comments(page, selectors: list[str]) -> list[str]:
    # A container that only wraps another one has no words of its own and drops out
    own = [normalize(e.evaluate(OWN_TEXT_SCRIPT, ", ".join(selectors))) for e in visible(comment_containers(page, selectors))]
    return [text[:500] for text in own if text]


def is_comment_of(text: str, author: str, quote: str) -> bool:
    """The author name stands on its own line at the top, and the quoted words come after it"""
    lines = [line.strip() for line in normalize(text).lower().split("\n") if line.strip()]
    for position, line in enumerate(lines[:3]):
        if line == author or line.startswith(author + " •"):
            return quote in "\n".join(lines[position + 1:])
    return False


def find_comment(page, step: dict, values: dict):
    """The one comment written by that author with those words; nested replies count as their own comments"""
    author, quote = normalize(values["author"]).lower(), normalize(values["quote"]).lower()
    selectors = ", ".join(step["selectors"])
    found = [element for element in visible(comment_containers(page, step["selectors"]))
             if is_comment_of(element.evaluate(OWN_TEXT_SCRIPT, selectors), author, quote)]
    if len(found) != 1:
        raise StepFailed("comment_not_unique" if found else "comment_not_found",
                         f"{len(found)} comments match that author and quote", step=step.get("id"),
                         comments=read_comments(page, step["selectors"])[:20])
    return found[0]


def open_reply(page, step: dict, values: dict):
    """Press Reply under that comment and return the text box that appears"""
    page.wait_for_selector(", ".join(step["selectors"]), timeout=STEP_WAIT_SECONDS * 1000)
    comment = find_comment(page, step, values)
    before = [element.element_handle() for element in visible(page.locator(EDITOR_SELECTOR))]
    buttons = []
    for name in step["names"]:
        buttons = visible(comment.get_by_role("button", name=names_pattern(name)))
        if buttons:
            break
    if not buttons:
        raise StepFailed("not_found", "that comment has no Reply button", step=step.get("id"))
    buttons[0].click()  # a comment's own button comes before those of the replies nested in it
    deadline = time.time() + STEP_WAIT_SECONDS
    while time.time() < deadline:
        new = [element for element in visible(page.locator(EDITOR_SELECTOR))
               if not any(element.evaluate("(a, b) => a === b", old) for old in before)]
        if len(new) == 1:
            return new[0]
        page.wait_for_timeout(300)
    raise StepFailed("not_found", "no single reply box appeared", step=step.get("id"))


def upload(page, step: dict, plan: dict) -> None:
    """Put the file in and wait for the page to show a preview of it"""
    inputs = page.locator("input[type=file]")
    deadline = time.time() + STEP_WAIT_SECONDS
    while not inputs.count() and time.time() < deadline:
        page.wait_for_timeout(300)
    if not inputs.count():
        raise StepFailed("not_found", "no file input appeared", step=step["id"])
    previews = len(visible(page.locator(PREVIEW_SELECTOR)))
    inputs.nth(inputs.count() - 1).set_input_files(plan["image"])
    deadline = time.time() + STEP_WAIT_SECONDS
    while len(visible(page.locator(PREVIEW_SELECTOR))) <= previews:
        if time.time() > deadline:
            raise StepFailed("image_not_shown", "the page shows no preview of the image", step=step["id"])
        page.wait_for_timeout(300)
    page.evaluate("([a, v]) => document.body.setAttribute(a, v)", [UPLOAD_ATTRIBUTE, plan["image_hash"]])


def select_option(element, step: dict, wanted: str) -> None:
    options = element.evaluate("(e) => [...e.options].map(o => [o.value, o.text.trim()])")
    match = next((value for value, _ in options if value == wanted), None) or \
        next((value for value, text in options if text == wanted), None)
    if match is None:
        raise StepFailed("option_not_found", f"{step['param']}: {wanted} is not offered", step=step["id"])
    element.select_option(match)


def top_dialog(page):
    dialogs = visible(page.locator(DIALOG_SELECTOR))
    return dialogs[-1].element_handle() if dialogs else None


def require_media_window(page, step: dict, state: dict) -> None:
    """Proof that Save belongs to the media window: a new dialog, or one showing the file just picked.
    Without it, Save could save the profile entry itself"""
    current = top_dialog(page)
    before = state.get("form_dialog")
    is_new = current is not None and (before is None or not current.evaluate("(a, b) => a === b", before))
    has_profile_boxes = current is not None and current.query_selector(
        f"[{FIELD_ATTRIBUTE}]:not([{FIELD_ATTRIBUTE}='media_title'])") is not None
    if current is None or has_profile_boxes or not (is_new or current.query_selector(PREVIEW_SELECTOR)):
        raise StepFailed("wrong_view", "the media window did not open; nothing was saved", step=step["id"])


def show_editor(page, step: dict) -> None:
    """Open the comment box when the page hides it; nothing is typed yet, so this press sends nothing"""
    page.wait_for_timeout(1500)
    if visible(page.locator(EDITOR_SELECTOR)):
        return
    for name in step["names"]:
        buttons = visible(page.get_by_role("button", name=names_pattern(name)))
        if len(buttons) == 1:
            buttons[0].click()
            return


def run_step(page, step: dict, plan: dict, state: dict) -> None:
    values, action, param = plan["values"], step["do"], step.get("param")
    needed = step.get("if_param")
    if needed and not (plan.get("image") if needed == "image" else needed in values):
        return
    if param and param not in values:
        return
    if step.get("in_media_window"):
        require_media_window(page, step, state)
    if step.get("opens_dialog"):
        state["form_dialog"] = top_dialog(page)
    if step.get("without_buttons"):
        if any(visible(scope_of(page).get_by_role("button", name=names_pattern(n))) for n in step["names"]):
            raise StepFailed("leftover_attachment", "the composer already holds an attachment; remove it first",
                             step=step["id"])
        return
    if step.get("when_no_editor"):
        show_editor(page, step)
        return
    if action == "upload":
        upload(page, step, plan)
        return
    if action == "open_reply":
        state["editor"] = open_reply(page, step, values)
        return
    if action == "fill_editor" and state.get("editor") is not None:
        element = state["editor"]
    else:
        element, state["matched"][step["id"]] = find_one(page, step)
    if action == "click":
        element.click()
        page.wait_for_timeout(500)
        return
    if action == "select":
        select_option(element, step, values[param])
    else:
        if step.get("must_be_empty") and normalize(read_value(element)) not in ("", normalize(values[param])):
            raise StepFailed("leftover_text", "the box already holds unsent text; keep or clear it first",
                             step=step["id"])
        if action == "fill_editor":
            element.click()
        element.fill(values[param])
        if action == "fill" and param in plan.get("not_kept", []):
            # The box closes with its sub-dialog, so it can only be checked now
            if normalize(read_value(element)) != normalize(values[param]):
                raise StepFailed("values_differ", "the box does not hold the approved value", fields=[param])
    mark(element, param)


def check_login(page) -> None:
    path = urlsplit(page.url).path
    if any(path.startswith(prefix) for prefix in LOGIN_PATHS):
        raise StepFailed("not_logged_in", "LinkedIn is asking to sign in", url_path=path)


def page_key(url: str) -> str:
    """Path to compare: LinkedIn replaces /in/me/ with the member's own name"""
    return re.sub(r"^/in/[^/]+", "/in/me", urlsplit(url).path).rstrip("/")


def kept_fields(plan: dict) -> list[str]:
    return [name for name in plan["values"] if name not in plan.get("not_kept", [])]


def mismatches(page, plan: dict) -> list[str]:
    """Fields whose box is gone or holds something other than the approved value"""
    wrong = []
    for name in kept_fields(plan):
        marked = page.locator(f"[{FIELD_ATTRIBUTE}='{name}']")
        if not marked.count() or normalize(read_value(marked.first)) != normalize(plan["values"][name]):
            wrong.append(name)
    if plan.get("image") and page.evaluate("(a) => document.body.getAttribute(a)", UPLOAD_ATTRIBUTE) != plan["image_hash"]:
        wrong.append("image")
    return wrong


def final_button(page, plan: dict):
    final = plan["final"]
    if not final.get("near_editor"):
        return find_one(page, final)
    level = page.locator(f"[{FIELD_ATTRIBUTE}='{plan['editor_param']}']").first
    for _ in range(8):
        level = level.locator("xpath=..")
        for name in final["names"]:
            found = visible(level.get_by_role("button", name=names_pattern(name)))
            if len(found) == 1:
                return found[0], name
    raise StepFailed("not_found", "no send button next to the text box", step="final",
                     candidates=page.evaluate(CANDIDATES_SCRIPT))


def screenshot(page, plan: dict) -> str | None:
    if not plan.get("screenshot"):
        return None
    page.screenshot(path=plan["screenshot"])
    return plan["screenshot"]


def fill(page, plan: dict) -> dict:
    # Keeps the system file dialog closed; files are set on the input directly
    page.on("filechooser", lambda chooser: None)
    page.goto(plan["base"] + plan["url"], wait_until="domcontentloaded")
    check_login(page)
    if page_key(page.url) != page_key(plan["url"]):
        raise StepFailed("wrong_page", "the site opened a different page", url_path=urlsplit(page.url).path)
    state = {"matched": {}}
    for step in plan["steps"]:
        run_step(page, step, plan, state)
    check_login(page)
    button, state["matched"]["final"] = final_button(page, plan)
    wrong = mismatches(page, plan)
    if wrong:
        raise StepFailed("values_differ", "the page does not show the approved values", fields=wrong)
    page.evaluate("([a, v]) => document.body.setAttribute(a, v)", [STAMP_ATTRIBUTE, plan["stamp"]])
    return {"ok": True, "matched": state["matched"], "checked": kept_fields(plan),
            "is_button_enabled": button.is_enabled(), "url_path": urlsplit(page.url).path,
            "screenshot": screenshot(page, plan)}


def submit(page, plan: dict) -> dict:
    """One press of the final button. `pressed` tells the caller whether anything may have been sent"""
    check_login(page)
    stamp = page.evaluate("(a) => document.body.getAttribute(a)", STAMP_ATTRIBUTE)
    if stamp != plan["stamp"] or page_key(page.url) != page_key(plan["filled_path"]):
        raise StepFailed("page_changed", "the window no longer holds this draft; nothing was pressed")
    wrong = mismatches(page, plan)
    if wrong:
        raise StepFailed("values_differ", "the page changed since fill; nothing was pressed", fields=wrong)
    kind = plan["success"]["kind"]
    before = listed_count(page, plan) if kind == "listed" else evidence_count(page, plan) if kind == "new_text" else 0
    button, _ = final_button(page, plan)
    if not button.is_enabled():
        raise StepFailed("button_disabled", "the send button is disabled; nothing was pressed")
    page.evaluate("(a) => document.body.removeAttribute(a)", STAMP_ATTRIBUTE)
    try:
        button.click()
        confirmed = wait_for_confirmation(page, plan, before)
        return {"ok": True, "pressed": True, "confirmed": confirmed, "url_path": urlsplit(page.url).path,
                "screenshot": screenshot(page, plan)}
    except Exception as error:
        return {"ok": True, "pressed": True, "confirmed": False, "reason": type(error).__name__}


def read(page, plan: dict) -> dict:
    """The user's own entries or the comments of one post"""
    page.goto(plan["base"] + plan["url"], wait_until="domcontentloaded")
    check_login(page)
    page.wait_for_timeout(1500)
    if plan["kind"] == "comments":
        return {"ok": True, "comments": [text[:300] for text in read_comments(page, plan["selectors"])[:30]]}
    rows = page.evaluate("""() => {
      const rows = {};
      const idOf = link => (link.getAttribute('href').match(/forms\\/(\\d+)/) || [])[1];
      for (const link of document.querySelectorAll('a[href*="/edit/forms/"]')) {
        const id = idOf(link);
        if (!id) continue;
        // The row is the largest box around the link that holds no other entry
        let item = link;
        while (item.parentElement && item.parentElement !== document.body
               && [...item.parentElement.querySelectorAll('a[href*="/edit/forms/"]')].every(a => !idOf(a) || idOf(a) === id)
               && item.parentElement.querySelectorAll('h1, h2').length === 0) {
          item = item.parentElement;
        }
        rows[id] = item.innerText.replace(/\\s*\\n\\s*/g, ' | ').trim().slice(0, 300);
      }
      return Object.entries(rows).map(([id, text]) => ({id, text}));
    }""")
    return {"ok": True, "entries": rows}


def status(page, plan: dict) -> dict:
    path = urlsplit(page.url).path
    on_site = page.url.startswith(plan["base"])
    return {"ok": True, "url_path": path, "is_on_site": on_site,
            "is_logged_in": on_site and path != "/" and not any(path.startswith(p) for p in LOGIN_PATHS)}


def run(page, plan: dict) -> dict:
    try:
        modes = {"fill": fill, "submit": submit, "read": read, "status": status, "collect": globals().get("collect")}
        return modes[plan["mode"]](page, plan)
    except StepFailed as failure:
        return {"ok": False, "code": failure.code, "error": str(failure), "pressed": False, **failure.details}
