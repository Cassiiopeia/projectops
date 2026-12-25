"""What the sign-in screen shows: whether a field may be filled, and why a password field did not come"""
from __future__ import annotations

import re

# Frames of a page that could not show the password field are searched in this order: code prompt > error > nothing
CODE_INPUT_SELECTOR = "input[autocomplete='one-time-code']"
SINGLE_CHARACTER_INPUT_SELECTOR = "input[maxlength='1']"
# One-box-per-digit prompts have at least this many boxes
MINIMUM_CODE_BOXES = 4
CODE_PROMPT_PATTERN = re.compile(r"verification code|two-factor|two-step|2-step|인증 ?코드|확인 ?코드|2단계 인증", re.IGNORECASE)
ERROR_SELECTOR = "[role='alert'], [aria-live='assertive'], .error, .error-message, #errMsg"
ERROR_TEXT_MAXIMUM_CHARACTERS = 200
# Drawn but not offered to the person: see-through, collapsed, off screen or hidden from assistive tools
_IS_OFFERED_SCRIPT = """element => {
    let opacity = 1;
    for (let node = element; node && node.nodeType === 1; node = node.parentElement) {
        opacity *= Number(getComputedStyle(node).opacity);
        if (node.getAttribute('aria-hidden') === 'true' || node.hasAttribute('inert')) return false;
    }
    const box = element.getBoundingClientRect();
    return opacity > 0.05 && box.width >= 2 && box.height >= 2 && box.right > 0 && box.bottom > 0;
}"""


def is_shown(field) -> bool:
    """Playwright's visible and also offered to the person: a password never goes into a field nobody sees"""
    try:
        return field.is_visible() and bool(field.evaluate(_IS_OFFERED_SCRIPT, timeout=1000))
    except Exception:  # noqa: BLE001 — the field or its frame went away: not shown
        return False


def describe_stuck_screen(page) -> tuple[str, str]:
    """(code, what is on screen) when the password field did not come"""
    error_text = ""
    is_code_asked = False
    for frame in page.frames:
        try:
            boxes = frame.locator(SINGLE_CHARACTER_INPUT_SELECTOR)
            if is_shown(frame.locator(CODE_INPUT_SELECTOR).first) or (
                    boxes.count() >= MINIMUM_CODE_BOXES and is_shown(boxes.first)):
                is_code_asked = True
            alert = frame.locator(ERROR_SELECTOR)
            for index in range(alert.count()):
                if not error_text and is_shown(alert.nth(index)):
                    error_text = alert.nth(index).inner_text(timeout=1000).strip()
            if not error_text and CODE_PROMPT_PATTERN.search(frame.locator("body").inner_text(timeout=1000)):
                is_code_asked = True
        except Exception:  # noqa: BLE001 — a frame that is loading or gone says nothing
            continue
    if is_code_asked:
        return "login_code_requested", "the screen asks for a verification code"
    if error_text:
        return "login_error_shown", f"the screen shows an error: {error_text[:ERROR_TEXT_MAXIMUM_CHARACTERS]}"
    return "password_field_not_shown", "no password field, code prompt or error is on the screen"
