"""pm_cli parser and run: subcommand declarations > argument parsing > command run (every error JSON has next)"""
from __future__ import annotations

from common.cli_parser import JSONArgumentParser, run_cli

from pro_pm import commands
from pro_pm.collect import DEFAULT_COMMENT_CALL_LIMIT
from pro_pm.memory_store import KINDS


def _add_overview_arguments(parser) -> None:
    parser.add_argument("--repos", default=None, help="owner/repo or GitHub URL, comma-separated (default: origin of the working folder)")
    parser.add_argument("--since", metavar="YYYY-MM-DD", default=None, help="window start (default today, UTC)")
    parser.add_argument("--comment-calls", type=int, default=DEFAULT_COMMENT_CALL_LIMIT,
                        help=f"comment reads per repo (default {DEFAULT_COMMENT_CALL_LIMIT}; the rest are listed as unread)")


def build_parser() -> JSONArgumentParser:
    parser = JSONArgumentParser(prog="pm_cli", description="pro-pm skill CLI: project overview over several repos (read-only on GitHub)")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, text, func in (
        ("status", "Running, waiting for a person, done, missing evidence and label problems per repo", commands.cmd_status),
        ("waiting", "Issues that wait for a person (feedback or needs-review label, or a decision line)", commands.cmd_waiting),
        ("gaps", "Closed done issues without evidence, status label problems, repos without status labels", commands.cmd_gaps),
        ("digest", "Numbers of a day: opened, closed done, merged PRs, evidence, running, waiting", commands.cmd_digest),
    ):
        p = sub.add_parser(name, help=text)
        _add_overview_arguments(p)
        if name == "gaps":
            p.add_argument("--ledger", action="store_true", help="also render the evidence ledger as a markdown table")
        p.set_defaults(func=func)
    p = sub.add_parser("memory", help="What pro-pm learned about this owner and repo: list, add, confirm, correct, delete")
    p.add_argument("action", choices=["list", "add", "confirm", "correct", "delete"])
    p.add_argument("--kind", choices=[k for k in KINDS if k != "gap"])
    p.add_argument("--repo", help="owner/repo, or * for every repo (list: comma-separated filter)")
    p.add_argument("--text", help="the rule, one line, 200 characters")
    p.add_argument("--id", type=int)
    p.add_argument("--confirmed", action="store_true", help="the person said so: the rule applies at once")
    p.set_defaults(func=commands.cmd_memory)
    return parser


def main(argv=None) -> int:
    return run_cli(build_parser(), argv)
