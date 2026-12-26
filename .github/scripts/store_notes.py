#!/usr/bin/env python3
# ===================================================================
# store_notes.py — prepares store release notes per language
# ===================================================================
#
# Why it exists
#   Copying one text to every store language shows Korean to en-US/ja/zh-Hans users.
#   But languages without a translation must not be dropped either — App Store Connect rejects review submission
#   if any language has an empty What's New (ENTITY_ERROR.ATTRIBUTE.REQUIRED, measured 2026-10-10).
#   So it uses the per-language text when there is one, else the default-language text.
#
# How to turn it on
#   version.yml  metadata.template.options.store_locales: ["ko-KR", "en-US", "ja-JP", "zh-CN"]
#   If languages differ per store, list them per store with store_locales_ios / store_locales_play (else shared).
#   The first item is the default language. **Without the key this script does nothing** — existing users
#   behave exactly as now (the caller sees "enabled": false and takes the old path).
#
# Where the text comes from
#   default language : --default-file (Korean notes built from CHANGELOG) or --override
#   Korean --override  : Korean listings only; other languages use their store_notes, none > exit 3
#   other languages  : store_notes[language] of that version in CHANGELOG.json. Missing or empty -> default-language text.
#                      But if that language file already exists and is not empty (notes the repo wrote itself), it is not overwritten.
#
# Usage
#   store_notes.py write --platform play --workspace . [--app-root app] --version 1.2.3 --version-code 136 \
#                        --default-file final_release_notes.txt
#   store_notes.py write --platform ios  --workspace . --version 1.2.3 --out-dir DIR \
#                        --default-file final_release_notes.txt [--override "fixed text"]
#   store_notes.py locales --platform ios        # show only the configured languages and their conversion
#   store_notes.py draft --platform ios --since 1.2.3   # notes of every later version, for the PR author to edit
#
# Output is always one JSON object. Exit 2: invalid arguments. Exit 3: a Korean override has no
# translation for another language. Anything else never blocks a deploy.
# ===================================================================
from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

from store_review import _version_key

# ------------------------- What may leave the repository ---------------------------
# Every outlet (CHANGELOG.md, testers, stores) reads notes through these two functions

# Heading that opens the release notes block of a release PR: an internal contract, never shown to users
_SUMMARY_HEADING_RE = re.compile(r"^\s*(?:#+\s*)?summary by coderabbit(?:\.ai)?\s*$", re.IGNORECASE | re.MULTILINE)
_SUMMARY_END = "<!-- end of auto-generated comment"
# Block headings and rules that carry no note ("\ub9b4..." = "release notes" in Korean)
_FRAME_LINE_RE = re.compile(
    "^\\s*(?:#+\\s*(?:release notes|\ub9b4\ub9ac\uc2a4 \ub178\ud2b8|\ub9b4\ub9ac\uc988 \ub178\ud2b8)\\s*$|(?:-{3,}|\\*{3,})\\s*$)",
    re.IGNORECASE)


def strip_release_frame(text: str) -> str:
    """Release notes without the block marker, its headings and HTML comments"""
    heading = _SUMMARY_HEADING_RE.search(text or "")
    if heading:
        text = text[heading.end():].split(_SUMMARY_END, 1)[0]
    text = re.sub(r"<!--.*?-->", "", text or "", flags=re.DOTALL)
    lines = [line.rstrip() for line in text.split("\n") if not _FRAME_LINE_RE.match(line)]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def note_groups(parsed_changes: dict | None) -> list[tuple[str, list[str]]]:
    """(title, items) of a CHANGELOG.json entry. A title without items is a note: older parsers saved each bullet so"""
    groups: list[tuple[str, list[str]]] = []
    for value in (parsed_changes or {}).values():
        if not isinstance(value, dict):
            continue
        title = (value.get("title") or "").strip()
        items = [item for item in value.get("items") or [] if item]
        if not items and title:
            title, items = "", [title]
        if not items:
            continue
        if not title and groups and not groups[-1][0]:
            groups[-1][1].extend(items)
        else:
            groups.append((title, items))
    return groups

HERE = Path(__file__).resolve().parent

# Language codes the stores accept — same as the fastlane 2.240.1 source.
#   App Store : fastlane_core/lib/fastlane_core/languages.rb  ALL_LANGUAGES
#   Google Play: supply/lib/supply/languages.rb              ALL_LANGUAGES (underscore -> hyphen)
# Passing a code not in the list makes deliver try to enable that language on the app, and supply rejects it.
# So invented codes are never passed through — outside the list, skip it for that store and report.
IOS_LANGUAGES = frozenset("""
ar-SA bn-BD ca cs da de-DE el en-AU en-CA en-GB en-US es-ES es-MX fi fr-CA fr-FR gu-IN he hi hr hu id it ja
kn-IN ko ml-IN mr-IN ms nl-NL no or-IN pa-IN pl pt-BR pt-PT ro ru sk sl-SI sv ta-IN te-IN th tr uk ur-PK vi
zh-Hans zh-Hant
""".split())
PLAY_LANGUAGES = frozenset("""
af am ar az-AZ be bg bn-BD ca cs-CZ da-DK de-DE el-GR en-AU en-CA en-GB en-IN en-SG en-US en-ZA es-419 es-ES
es-US et eu-ES fa fi-FI fil fr-CA fr-FR gl-ES hi-IN hr hu-HU hy-AM id is-IS it-IT iw-IL ja-JP ka-GE km-KH
kn-IN ko-KR ky-KG lo-LA lt lv mk-MK ml-IN mn-MN mr-IN ms ms-MY my-MM ne-NP nl-NL no-NO pl-PL pt-BR pt-PT rm
ro ru-RU si-LK sk sl sr sv-SE sw ta-IN te-IN th tr-TR uk vi zh-CN zh-HK zh-TW zu
""".split())

# Pairs that naming rules alone cannot match (Play -> App Store). _ios_for below finds the rest by rule.
_PLAY_TO_IOS_EXCEPTIONS = {
    "zh-CN": "zh-Hans", "zh-TW": "zh-Hant", "zh-HK": "zh-Hant",
    "iw-IL": "he", "es-419": "es-MX", "ar": "ar-SA", "sl": "sl-SI",
}


def _ios_for(play_code: str) -> str | None:
    """App Store code matching a Play code. None if there is none (that language is not on the App Store)."""
    if play_code in _PLAY_TO_IOS_EXCEPTIONS:
        return _PLAY_TO_IOS_EXCEPTIONS[play_code]
    if play_code in IOS_LANGUAGES:
        return play_code
    base = play_code.split("-")[0]
    if base in IOS_LANGUAGES:                      # fi-FI → fi, ko-KR → ko, hi-IN → hi, ms-MY → ms
        return base
    regional = [c for c in IOS_LANGUAGES if c.split("-")[0] == base]
    return regional[0] if len(regional) == 1 else None


# Canonical form is Play style (ko-KR). App Store forms (ko, zh-Hans) written by the user map to the same canonical form.
CANONICAL_TO_IOS = {pc: ic for pc in sorted(PLAY_LANGUAGES) if (ic := _ios_for(pc))}
ALIASES: dict[str, str] = {}
for _pc, _ic in sorted(CANONICAL_TO_IOS.items()):
    # When one App Store code has several Play codes (zh-Hant <- zh-TW, zh-HK), pin the one whose region form is representative
    ALIASES.setdefault(_ic.lower(), _pc)
ALIASES.update({"zh-hant": "zh-TW", "ms": "ms", "ko": "ko-KR", "ja": "ja-JP"})
for _ic in IOS_LANGUAGES:                          # App Store-only languages not on Play (or-IN, pa-IN, ur-PK, etc.)
    ALIASES.setdefault(_ic.lower(), _ic)

# Per-store limits (with margin). Exceeding them rejects the whole upload.
LIMITS = {"play": (480, "char"), "ios": (3800, "byte")}
FALLBACK_TEXT = "버그를 수정하고 안정성을 개선했습니다."


# Sections and lines that mean nothing to a store visitor (matched on the section title / the line itself)
_INTERNAL_SECTION = re.compile(r"문서|기타|내부|document|\bdocs?\b|\bother\b|\bchore\b|\btests?\b|internal", re.IGNORECASE)
_INTERNAL_WORDS = re.compile(
    r"(?<![A-Za-z])(?:CI|CD|PR|TestFlight|CHANGELOG|workflows?|refactor\w*|commits?|projectops|pipelines?|dependenc\w*)(?![A-Za-z])"
    r"|워크플로|파이프라인|테스트 빌드|내부 테스트|리팩터|커밋", re.IGNORECASE)
_SECTION_LINE = re.compile(r"^\s*(?:[-*]\s+)?(?:\*\*(?P<bold>[^*]+)\*\*|#{1,6}\s+(?P<heading>.+?))\s*:?\s*$")
_BULLET_LINE = re.compile(r"^\s*[-*•]\s+(?P<item>.+)$")

# A store must not show the other platform's name in What's New (App Review Guideline 2.3.10)
_OTHER_PLATFORM = {
    "ios": re.compile(
        r"(?<![A-Za-z])(?:android|google ?play|play ?store)(?![A-Za-z])|안드로이드|구글 ?플레이|플레이 ?스토어|アンドロイド|安卓",
        re.IGNORECASE),
    "play": re.compile(
        r"(?<![A-Za-z])(?:ios|ipados|iphone|ipad|app ?store|testflight)(?![A-Za-z])|아이폰|아이패드|앱 ?스토어|アイフォン",
        re.IGNORECASE),
}


def drop_other_platform_lines(text: str, platform: str | None) -> str:
    """Lines naming the other platform are left out. Without a platform the text is returned as is."""
    pattern = _OTHER_PLATFORM.get(platform or "")
    if not pattern:
        return text
    return "\n".join(line for line in (text or "").splitlines() if not pattern.search(line)).strip()


# Sentence per language for a listing that must not receive Korean text
FALLBACK_BY_LANGUAGE = {
    "en": "Bug fixes and stability improvements.",
    "ja": "不具合の修正と安定性の向上を行いました。",
    "zh": "修复了一些问题，提升了稳定性。",
    "es": "Corrección de errores y mejoras de estabilidad.",
}
_HANGUL = re.compile(r"[가-힣]")


def _plain_item(line: str) -> str:
    """One bullet without markdown, links or issue numbers"""
    line = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", line)
    line = re.sub(r"https?://\S+", "", line)
    line = re.sub(r"\(\s*(?:(?:PR|issue|이슈)\s*)?#\d+(?:\s*,\s*#\d+)*\s*\)", "", line, flags=re.IGNORECASE)
    line = re.sub(r"(?:(?:PR|issue|이슈)\s*)?(?<![\w&])#\d+", "", line, flags=re.IGNORECASE)
    line = re.sub(r"\*\*|__|`", "", line)
    return re.sub(r"\s{2,}", " ", line).strip(" -:,")


def plain_store_text(notes: str, platform: str | None = None) -> str:
    """Release notes > the user-facing bullet lines as plain text. Empty when nothing is left.

    Only bullets count, so headers like "version X update" drop out. A whole internal section and any line
    with a development word are left out. With a platform, lines naming the other platform are left out too.
    """
    items: list[str] = []
    is_internal_section = False
    for line in (notes or "").splitlines():
        section = _SECTION_LINE.match(line)
        if section:
            is_internal_section = bool(_INTERNAL_SECTION.search(section.group("bold") or section.group("heading")))
            continue
        bullet = _BULLET_LINE.match(line)
        if not bullet or is_internal_section:
            continue
        # References are removed first, so "..., PR #7" does not drop the whole line
        item = _plain_item(bullet.group("item"))
        if len(item) > 1 and not _INTERNAL_WORDS.search(item) and item not in items:
            items.append(item)
    return drop_other_platform_lines("\n".join("• " + item for item in items), platform)


def canonical(locale: str) -> str:
    """Normalize a language form to canonical (Play style). ko_KR and KO-kr are the same. Unknown forms stay as is."""
    loc = (locale or "").strip().replace("_", "-")
    if loc in PLAY_LANGUAGES:
        return loc
    lower = loc.lower()
    for code in PLAY_LANGUAGES:                    # Play codes differing only in case
        if code.lower() == lower:
            return code
    return ALIASES.get(lower, loc)


def store_code(platform: str, locale: str) -> str | None:
    """Language code the store accepts. None if the store lacks the language — the caller skips it and reports."""
    c = canonical(locale)
    if platform == "ios":
        if c in IOS_LANGUAGES:                     # an App Store-only language received as canonical
            return c
        return CANONICAL_TO_IOS.get(c)
    return c if c in PLAY_LANGUAGES else None


def _read_list(version_yml_text: str, key: str) -> list[str] | None:
    """options.<key> inline array. None without the key; otherwise a de-duplicated list in canonical form."""
    for line in version_yml_text.splitlines():
        if line.lstrip().startswith("#"):
            continue
        m = re.match(rf"^\s+{key}:\s*\[([^\]]*)\]", line)
        if m:
            raw = [s.strip().strip("\"'") for s in m.group(1).split(",")]
            seen: list[str] = []
            for loc in raw:
                c = canonical(loc)
                if c and c not in seen:
                    seen.append(c)
            return seen
    return None


def read_store_locales(version_yml_text: str, platform: str | None = None) -> list[str]:
    """Languages this store uses. Empty list if none — the caller keeps the old behavior.

    Language sets can differ per store. With store_locales_ios / store_locales_play that store
    uses it, else the shared store_locales. A language the App Store lacks would make deliver enable it
    on the app (checked in the fastlane source), so it must be narrowable per store.
    """
    if platform in ("ios", "play"):
        own = _read_list(version_yml_text, f"store_locales_{platform}")
        if own:
            return own
    return _read_list(version_yml_text, "store_locales") or []


def locale_text(release: dict | None, locale: str, default_text: str,
                platform: str | None = None) -> tuple[str, str]:
    """(text, source). An empty per-language text falls back to the default-language text — an empty What's New fails review submission."""
    notes = (release or {}).get("store_notes") or {}
    for key, value in notes.items():
        if canonical(key) == locale and str(value or "").strip():
            # A translation written without bullets is kept as written
            text = drop_other_platform_lines(plain_store_text(str(value)) or str(value).strip(), platform)
            if text:
                return text, "store_notes"
    return default_text, "default"


def guarded_default(locale: str, default_text: str) -> str:
    """The default-language text, unless it would put Korean into another language's listing"""
    language = locale.split("-")[0]
    if language != "ko" and language in FALLBACK_BY_LANGUAGE and _HANGUL.search(default_text):
        return FALLBACK_BY_LANGUAGE[language]
    return default_text


def find_release(changelog: dict | None, version: str) -> dict | None:
    for rel in (changelog or {}).get("releases") or []:
        if str(rel.get("version")) == str(version):
            return rel
    return None


def _is_wrong_language(locale: str, text: str) -> bool:
    """Korean text for a listing that is not Korean"""
    return locale.split("-")[0] != "ko" and bool(_HANGUL.search(text))


def _read_changelog(ws: Path) -> dict | None:
    try:
        return json.loads(_read(str(ws / "CHANGELOG.json")) or "null")
    except ValueError:
        return None


def _notes_language(version_yml_text: str) -> str:
    """version.yml options.language: the language CHANGELOG.json items are written in (default ko)"""
    match = re.search(r"^\s+language:\s*[\"']?([A-Za-z]{2})", version_yml_text, re.MULTILINE)
    return match.group(1).lower() if match else "ko"


def _release_lines(release: dict, locale: str, notes_language: str, platform: str) -> list[str]:
    """One version's store lines in one language. Empty if that version has no text in it."""
    text, source = locale_text(release, locale, "", platform)
    if source != "store_notes":
        if locale.split("-")[0] != notes_language:
            return []
        markdown = "\n".join(f"### {title}\n" + "\n".join(f"- {item}" for item in items)
                             for title, items in note_groups(release.get("parsed_changes")))
        text = plain_store_text(markdown, platform)
    return [line.lstrip("•-* ").strip() for line in text.splitlines() if line.strip()]


def cmd_draft(args) -> dict:
    """Collect the notes of every version after --since. Prints only; the deploy PR author edits and pastes."""
    ws = Path(args.workspace)
    version_yml = _read(str(ws / "version.yml"))
    notes_language = _notes_language(version_yml)
    locales = read_store_locales(version_yml, args.platform) or [notes_language]
    since = _version_key(args.since)
    if since is None:
        return {"ok": False, "error": f"--since is not a version: {args.since}"}
    releases = sorted((release for release in (_read_changelog(ws) or {}).get("releases") or []
                       if (_version_key(release.get("version")) or ()) > since),
                      key=lambda release: _version_key(release.get("version")), reverse=True)
    if not releases:
        return {"ok": False, "error": f"no CHANGELOG.json version after {args.since}"}

    limit, mode = LIMITS[args.platform]
    drafts = {}
    for loc in locales:
        items: list[str] = []
        missing = []
        for release in releases:
            lines = _release_lines(release, loc, notes_language, args.platform)
            if not lines:
                missing.append(str(release.get("version")))
            items.extend(line for line in lines if line not in items)
        text = "\n".join("- " + item for item in items)
        size = len(text.encode("utf-8")) if mode == "byte" else len(text)
        drafts[loc] = {"text": text, "size": size, "limit": limit, "unit": mode, "over_limit": size > limit,
                       "missing_versions": missing}
    return {"ok": True, "since": args.since, "versions": [str(release.get("version")) for release in releases], "drafts": drafts}


def _truncate(path: Path, platform: str) -> None:
    limit, mode = LIMITS[platform]
    # Truncation logic lives in one place (truncate_release_notes.py) — emoji sequences and byte boundaries are handled there
    subprocess.run([sys.executable, str(HERE / "truncate_release_notes.py"), str(path), str(limit), mode],
                   check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _read(path: str | None) -> str:
    if not path:
        return ""
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace").replace("\r\n", "\n").strip()
    except OSError:
        return ""


def cmd_locales(args) -> dict:
    ws = Path(args.workspace)
    locales = read_store_locales(_read(str(ws / "version.yml")), args.platform)
    return {"enabled": bool(locales), "default": locales[0] if locales else None,
            "locales": [{"locale": l, "code": store_code(args.platform, l)} for l in locales],
            "unsupported": [l for l in locales if store_code(args.platform, l) is None]}


def cmd_write(args) -> dict:
    ws = Path(args.workspace)
    locales = read_store_locales(_read(str(ws / "version.yml")), args.platform)
    if not locales:
        # Without the key do nothing — the promise not to change existing users' behavior
        return {"enabled": False}

    default_text = (args.override or "").strip()
    if not default_text:
        default_text = drop_other_platform_lines(_read(args.default_file), args.platform)
    if not default_text:
        default_text = FALLBACK_TEXT

    release = find_release(_read_changelog(ws), args.version)
    is_fixed = bool((args.override or "").strip())
    if is_fixed:
        untranslated = [loc for loc in locales
                        if store_code(args.platform, loc) and _is_wrong_language(loc, default_text)
                        and locale_text(release, loc, "", args.platform)[1] != "store_notes"]
        if untranslated:
            return {"enabled": True, "ok": False, "untranslated": untranslated,
                    "error": f"the override is Korean and {args.version} has no store_notes for {', '.join(untranslated)}"}

    if args.platform == "play":
        if not args.version_code:
            return {"enabled": True, "ok": False, "error": "play needs --version-code"}
        # In a monorepo with the app in a subfolder, version.yml (repo root) and android/ (app root) differ
        base = Path(args.app_root or args.workspace) / "android" / "fastlane" / "metadata" / "android"
    else:
        if not args.out_dir:
            return {"enabled": True, "ok": False, "error": "ios needs --out-dir"}
        base = Path(args.out_dir)

    written, unsupported = [], []
    for i, loc in enumerate(locales):
        code = store_code(args.platform, loc)
        if code is None:
            # A language code this store lacks. Passing it makes deliver try to enable the language and supply reject it.
            unsupported.append(loc)
            print(f"⚠️ store_notes: '{loc}' is not a {args.platform} store language code, skipping", file=sys.stderr)
            continue
        # A translation wins for its language unless a fixed text in that language was asked for
        is_override = is_fixed and not _is_wrong_language(loc, default_text)
        text, source = (default_text, "default") if is_override else locale_text(release, loc, default_text, args.platform)
        if source == "default" and not is_fixed:
            text = guarded_default(loc, default_text)
        if args.platform == "play":
            target = base / code / "changelogs" / f"{args.version_code}.txt"
        else:
            target = base / f"{code}.txt"
        target.parent.mkdir(parents=True, exist_ok=True)
        # Without a translation, an already prepared file (per-language notes the repo wrote, etc.) is not overwritten with the default text.
        # Overwriting would regress hand-written English notes into Korean. Fill with the default text only when empty or missing.
        if i > 0 and source == "default" and target.is_file() and target.read_text(encoding="utf-8", errors="replace").strip():
            written.append({"locale": loc, "code": code, "source": "existing", "file": str(target)})
            continue
        target.write_text(text + "\n", encoding="utf-8")
        _truncate(target, args.platform)
        written.append({"locale": loc, "code": code, "source": source, "file": str(target)})

    pruned = []
    if args.platform == "play":
        # If a language folder not in the list has notes for this version (ko-KR made by the old path, etc.), remove them.
        # Otherwise text still gets uploaded for languages removed from the list.
        listed = {c for l in locales if (c := store_code("play", l))}
        if base.is_dir():
            for d in sorted(p for p in base.iterdir() if p.is_dir() and p.name not in listed):
                stale = d / "changelogs" / f"{args.version_code}.txt"
                if stale.is_file():
                    stale.unlink()
                    pruned.append(d.name)
    return {"enabled": True, "ok": True, "default": locales[0], "written": written, "pruned": pruned,
            "unsupported": unsupported,
            "translated": [w["locale"] for w in written if w["source"] == "store_notes"],
            "fell_back": [w["locale"] for w in written[1:] if w["source"] == "default"],
            "kept": [w["locale"] for w in written[1:] if w["source"] == "existing"]}


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Prepare store release notes per language (#829)")
    sub = p.add_subparsers(dest="cmd", required=True)
    for name in ("write", "locales", "draft"):
        s = sub.add_parser(name)
        s.add_argument("--platform", choices=["play", "ios"], required=True)
        s.add_argument("--workspace", default=".")
    sub.choices["draft"].add_argument("--since", required=True, help="Last version submitted or released on the store")
    w = sub.choices["write"]
    w.add_argument("--version", required=True)
    w.add_argument("--version-code", default="")
    w.add_argument("--default-file", default="")
    w.add_argument("--override", default="", help="Pin the default-language text to this value (STORE_WHATS_NEW_OVERRIDE)")
    w.add_argument("--out-dir", default="")
    w.add_argument("--app-root", default="", help="App folder that contains android/ (default: --workspace)")
    args = p.parse_args(argv)
    result = {"write": cmd_write, "locales": cmd_locales, "draft": cmd_draft}[args.cmd](args)
    sys.stdout.write(json.dumps(result, ensure_ascii=False) + "\n")
    return 3 if result.get("untranslated") else 0


if __name__ == "__main__":
    sys.exit(main())
