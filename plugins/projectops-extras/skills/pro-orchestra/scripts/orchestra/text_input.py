"""Text for a command from a flag or from a file: the file route keeps shell characters in the text away from any shell"""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Optional, Union

from .refusal import Refusal

# Largest text file a summary, reason, message or decision may be read from (a long result belongs in a file of its own)
MAX_TEXT_FILE_BYTES = 64 * 1024


def text_or_file(text: Optional[str], file_path: Optional[str]) -> Union[Optional[str], Refusal]:
    """The flag's text, or the content of the file (None when neither was given)"""
    if file_path is None:
        return text
    path = Path(file_path).expanduser()
    try:
        if path.stat().st_size > MAX_TEXT_FILE_BYTES:
            return Refusal("bad_text_file", {"file": str(path), "problem": f"larger than {MAX_TEXT_FILE_BYTES // 1024} KB"})
        content = path.read_text(encoding="utf-8-sig", errors="replace").strip()
    except OSError as error:
        return Refusal("bad_text_file", {"file": str(path), "problem": error.strerror or type(error).__name__})
    if not content:
        return Refusal("bad_text_file", {"file": str(path), "problem": "empty"})
    return content


def add_text_source(parser: argparse.ArgumentParser, flag: str, description: str, is_required: bool) -> None:
    """--<flag> and --<flag>-file as a pair of which at most one may be given (is_required: exactly one)"""
    source = parser.add_mutually_exclusive_group(required=is_required)
    source.add_argument(f"--{flag}", help=f"{description} (in single quotes: backticks and $ inside double quotes run commands; "
                                           f"prefer --{flag}-file)")
    source.add_argument(f"--{flag}-file", help=f"file holding {description}")
