"""Writing direction: the user's own tone and rules, plus a check that flags a draft before it is shown"""
from __future__ import annotations

import re

from linkedin_ops import projectops_paths, store

# Phrases that read as machine-written or as advertising, in the two supported languages
STOCK_PHRASES = ["delve", "game-changer", "game changer", "unlock", "leverage", "seamless", "cutting-edge",
                 "revolutionize", "excited to announce", "thrilled to", "in today's fast-paced", "stay tuned",
                 "혁신적인", "획기적인", "게임 체인저", "놀라운", "압도적", "완벽한 솔루션", "다양한 기능을 제공",
                 "을 소개합니다", "주목해 주세요"]
AI_MENTION = r"(?i)\b(built|made|written|created)\s+(with|by)\s+(claude|ai|chatgpt|gpt|copilot)|(claude|AI|챗GPT)로 (만든|만들|작성)"


def voice() -> dict:
    config = store.read_json(projectops_paths.config_file(), {})
    merged = {}
    for layer in (config.get("preferences"), (config.get("skills") or {}).get("pro-linkedin")):
        merged.update(layer or {})
    return {"language": merged.get("language", ""), "tone": merged.get("tone", ""),
            "rules": merged.get("rules", []), "banned": merged.get("banned", [])}


def change_voice(key: str, value: str, is_removal: bool = False) -> dict:
    """tone and language are replaced; rules and banned are lists"""
    path = projectops_paths.config_file()
    config = store.read_json(path, {})
    section = config.setdefault("skills", {}).setdefault("pro-linkedin", {})
    if key in ("tone", "language"):
        section[key] = "" if is_removal else value
    elif key in ("rules", "banned"):
        current = [item for item in section.get(key, []) if item != value]
        section[key] = current if is_removal else [*current, value]
    else:
        raise store.SettingError("key must be tone, language, rules or banned")
    store.write_json(path, config)
    return voice()


def check(text: str, banned: list[str] | None = None) -> list[dict]:
    banned = voice()["banned"] if banned is None else banned
    lines = [line for line in text.splitlines() if line.strip()]
    bullets = sum(bool(re.match(r"\s*([-•·▶✅✔]|\d+\.)\s", line)) for line in lines)
    flags = [("stock_phrase", word) for word in STOCK_PHRASES if word.lower() in text.lower()]
    flags += [("banned_by_user", word) for word in banned if word.lower() in text.lower()]
    if re.search(AI_MENTION, text):
        flags.append(("mentions_ai_tool", "keep only if the user asked for it"))
    if bullets >= 4 and bullets > len(lines) / 2:
        flags.append(("feature_list", "mostly bullet lines; tell what happened and why it mattered"))
    if len(re.findall("[\U0001F300-\U0001FAFF✀-➿]", text)) > 5:
        flags.append(("many_emoji", "more than five"))
    if len(re.findall(r"#\w+", text)) > 4:
        flags.append(("many_hashtags", "keep four or fewer"))
    if len(text) > 1800:
        flags.append(("long", f"{len(text)} characters"))
    first = lines[0] if lines else ""
    if len(first) > 150:
        flags.append(("slow_hook", "the first line is cut at 'see more'"))
    return [{"rule": rule, "found": found} for rule, found in flags]
