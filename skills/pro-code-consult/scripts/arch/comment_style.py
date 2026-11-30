"""Comment style profile of owned production code: language, doc comment form per language, typical length

Facts for writing new comments the way the repo already does. No verdicts.
"""
from __future__ import annotations

import re
from statistics import median

HANGUL_PATTERN = re.compile(r"[가-힣]")
LATIN_PATTERN = re.compile(r"[A-Za-z]")
COMMENT_MARKER_PATTERN = re.compile(r"^(?:/\*\*?|\*/?|///?|#!?|\"\"\"|''')\s*|\s*(?:\*/|\"\"\"|''')$")
# Below this many comment blocks a language gets no profile (too few to call a style)
MINIMUM_BLOCKS = 20
# Comment language: share of comment lines with Hangul (above KOREAN_SHARE = ko, below ENGLISH_SHARE = en)
KOREAN_SHARE = 0.6
ENGLISH_SHARE = 0.1


def block_form(first_line: str) -> str:
    """Doc comment form of a block from its first line"""
    if first_line.startswith(('"""', "'''")):
        return "docstring"
    if first_line.startswith("/**"):
        return "block_doc"
    if first_line.startswith("///"):
        return "triple_slash"
    if first_line.startswith("/*"):
        return "block"
    return "line"


class CommentStyleCollector:
    def __init__(self):
        self.korean_lines = 0
        self.latin_lines = 0
        self.blocks_by_language: dict[str, list[tuple[str, int, int]]] = {}

    def add(self, language: str, blocks: list) -> None:
        """blocks: comment_blocks() output of one production file"""
        for _, length, contents in blocks:
            texts = [COMMENT_MARKER_PATTERN.sub("", c).strip() for c in contents]
            for text in texts:
                if HANGUL_PATTERN.search(text):
                    self.korean_lines += 1
                elif LATIN_PATTERN.search(text):
                    self.latin_lines += 1
            words = sum(len(t.split()) for t in texts)
            self.blocks_by_language.setdefault(language, []).append((block_form(contents[0]), length, words))

    def profile(self) -> dict:
        total = self.korean_lines + self.latin_lines
        korean_share = self.korean_lines / total if total else 0.0
        language = "ko" if korean_share > KOREAN_SHARE else "en" if korean_share < ENGLISH_SHARE else "mixed"
        by_language = {}
        for name, blocks in sorted(self.blocks_by_language.items()):
            if len(blocks) < MINIMUM_BLOCKS:
                continue
            forms: dict[str, int] = {}
            for form, _, _ in blocks:
                forms[form] = forms.get(form, 0) + 1
            doc_blocks = [length for form, length, _ in blocks if form in ("docstring", "block_doc", "triple_slash")]
            by_language[name] = {
                "blocks": len(blocks),
                "forms": dict(sorted(forms.items(), key=lambda item: -item[1])),
                "median_words": round(median(words for _, _, words in blocks), 1),
                "share_one_line_doc": round(sum(1 for length in doc_blocks if length == 1) / len(doc_blocks), 2) if doc_blocks else None,
            }
        return {"language": language, "korean_line_share": round(korean_share, 2), "by_language": by_language}
