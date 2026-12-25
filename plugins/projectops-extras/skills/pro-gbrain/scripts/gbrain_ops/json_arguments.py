"""JSON argument parser shared by every projectops CLI: argparse errors > an exception carrying the failing parser,
and one bad_args answer built from it (that subcommand's usage and --help hint, not the top-level list).
Output options for standalone CLIs without their own: --field a.b (that value; strings printed raw) and --fields a,b ({path: value}).

Standard library only and no other projectops imports: standalone CLIs (extras skills, arch_cli) get generated copies
through scripts/sync_extras.py. Edit this original only.
"""
from __future__ import annotations

import argparse
import errno
import json
import os
import stat
import sys
from dataclasses import dataclass

# Every CLI imports this module, so its answers are UTF-8 also on a Windows code page such as cp949
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8", errors="replace")

# Output options taking one value, anywhere in argv: --field a.b.0 / --fields a,b
FIELD_OPTION = "--field"
FIELDS_OPTION = "--fields"


def _is_reader_gone(error: OSError, stream) -> bool:
    """A closed pipe: BrokenPipeError, on Windows EINVAL. EINVAL of anything that is not a pipe (bad handle) stays an error"""
    if isinstance(error, BrokenPipeError):
        return True
    if os.name != "nt" or error.errno != errno.EINVAL:
        return False
    try:
        return stat.S_ISFIFO(os.fstat(stream.fileno()).st_mode)
    except (OSError, ValueError):
        return False


def write_line(text: str, stream=None) -> None:
    """One answer line (stdout unless given). A reader that exited first (head, a script that never reads) is not an error:
    later output and the exit flush go to devnull, so no traceback follows"""
    stream = stream or sys.stdout
    try:
        stream.write(text + "\n")
        stream.flush()
    except OSError as error:
        if not _is_reader_gone(error, stream):
            raise
        os.dup2(os.open(os.devnull, os.O_WRONLY), stream.fileno())


class BadArgumentsExit(SystemExit):
    """Argument error raised instead of argparse's stderr text and exit 2; parser = the parser that rejected the input"""

    def __init__(self, message: str, parser: argparse.ArgumentParser):
        super().__init__(2)
        self.message = message
        self.parser = parser


class PipeSafeArgumentParser(argparse.ArgumentParser):
    """argparse whose --help survives a reader that exits first"""

    def print_help(self, file=None) -> None:
        write_line(self.format_help().rstrip("\n"), file)


class JsonArgumentParser(PipeSafeArgumentParser):
    """argparse that raises BadArgumentsExit. Unknown arguments after a subcommand are rejected by that subcommand's
    parser, so the answer carries its usage (argparse itself reports them from the top-level parser)"""

    def error(self, message: str) -> None:
        raise BadArgumentsExit(message, self)

    def exit(self, status: int = 0, message: str | None = None) -> None:
        if status == 0:
            super().exit(status, message)
            return
        raise BadArgumentsExit(message or "exit", self)

    def add_subparsers(self, **kwargs):
        kwargs.setdefault("parser_class", type(self))
        action = super().add_subparsers(**kwargs)
        add_parser = action.add_parser

        def add_subcommand_parser(name, **parser_kwargs):
            subcommand_parser = add_parser(name, **parser_kwargs)
            subcommand_parser.is_subcommand_parser = True
            return subcommand_parser

        action.add_parser = add_subcommand_parser
        return action

    def parse_known_args(self, args=None, namespace=None):
        parsed, extras = super().parse_known_args(args, namespace)
        # Only subcommand parsers reject leftovers: a top-level caller of parse_known_args still gets them back
        if extras and getattr(self, "is_subcommand_parser", False):
            raise BadArgumentsExit(f"unrecognized arguments: {' '.join(extras)}", self)
        return parsed, extras


def bad_args_response(error: BadArgumentsExit) -> dict:
    """BadArgumentsExit > bad_args answer: usage and --help of the parser that rejected the input"""
    return {
        "ok": False,
        "code": "bad_args",
        "summary": error.message,
        "error": error.message,
        "usage": error.parser.format_usage().strip(),
        "next": f"check the arguments with `{error.parser.prog} --help`, fix them and run again",
    }


@dataclass(frozen=True)
class OutputFields:
    """Requested response paths; should_return_object: --fields > {path: value} JSON even for one path"""

    spec: str
    should_return_object: bool


def split_output_options(argv: list) -> tuple:
    """argv > (argv without --field/--fields and their value, OutputFields or None)"""
    rest, output_fields, skip_next = [], None, False
    for position, token in enumerate(argv):
        option_name, has_inline_value, inline_value = token.partition("=")
        if skip_next:
            skip_next = False
        elif option_name in (FIELD_OPTION, FIELDS_OPTION) and (has_inline_value or position + 1 < len(argv)):
            value = inline_value if has_inline_value else argv[position + 1]
            skip_next = not has_inline_value
            output_fields = OutputFields(value, option_name == FIELDS_OPTION)
        else:
            rest.append(token)
    return rest, output_fields


def render_fields(payload: dict, output_fields: OutputFields) -> tuple:
    """Success payload > (text to print, is_found). A missing path > field_not_found JSON with the top-level keys"""
    paths = [path.strip() for path in output_fields.spec.split(",") if path.strip()]
    values = {}
    for path in paths:
        try:
            values[path] = _lookup(payload, path)
        except (KeyError, IndexError, ValueError, TypeError):
            missing = {"ok": False, "code": "field_not_found", "summary": f"the response has no '{path}'",
                       "next": "run again without --field to see the keys", "keys": sorted(payload)}
            return json.dumps(missing, ensure_ascii=False), False
    if len(paths) == 1 and not output_fields.should_return_object:
        value = values[paths[0]]
        return (value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)), True
    return json.dumps(values, ensure_ascii=False, default=str), True


def _lookup(payload, dotted_path: str):
    """a.b.0 path > value (KeyError, IndexError or ValueError when missing)"""
    current = payload
    for part in dotted_path.split("."):
        if isinstance(current, list):
            current = current[int(part)]
        elif isinstance(current, dict):
            current = current[part]
        else:
            raise KeyError(part)
    return current
