"""Parser assembly: register COMMANDS from commands/ modules in HELP_ORDER."""
from __future__ import annotations

import functools

from common.cli_parser import JSONArgumentParser
from pro_github.commands import (
    actions, actions_secrets, api_call, assignees, comments, conventions, evidence_gaps, finish, images, issue_proof, issues, labels, pulls,
    repository, repository_admin,
)
from pro_github.commands import defer_line, issue_status
from pro_github.commands import capture, umbrella
from pro_github.commands import moved_check
from pro_github.commands import setup
from pro_github.registry import Command

# Order shown in help and the invalid choice list. Commands not listed here follow by name
HELP_ORDER = (
    "get-issue", "get-issues", "create-issue", "list-issues", "update-issue", "close-issue", "reopen-issue", "finish-issue", "issue-proof", "evidence-gaps",
    "add-comment", "list-comments", "edit-comment", "delete-comment",
    "list-labels", "add-labels", "remove-label", "set-labels", "add-assignees", "remove-assignees",
    "create-pr", "list-prs", "update-pr", "get-pr", "add-pr-comment", "close-pr", "reopen-pr", "merge-pr",
    "search-issues", "get-output-path", "normalize-title", "create-branch-name", "get-commit-template",
    "explore", "create-repo", "update-repo", "delete-repo", "upload-image", "delete-image", "secrets", "actions", "api",
)
HELP_ORDER += ("capture", "umbrella")

_MODULES = (issues, finish, issue_proof, evidence_gaps, comments, labels, assignees, pulls, conventions, repository, repository_admin, images,
            actions_secrets, actions, api_call)
_MODULES += (issue_status, defer_line)
# Issue-driven work across many issues: requests in, umbrella status out
_MODULES += (capture, umbrella)
_MODULES += (moved_check,)
_MODULES += (setup,)


def load_commands() -> list[Command]:
    """Collect module declarations > check for duplicate names > sort by HELP_ORDER"""
    found: dict[str, Command] = {}
    for module in _MODULES:
        for command in module.COMMANDS:
            if command.name in found:
                raise ValueError(f"duplicate subcommand name: {command.name}")
            found[command.name] = command
    first = [found[name] for name in HELP_ORDER if name in found]
    rest = [found[name] for name in sorted(found) if name not in HELP_ORDER]
    return first + rest


class _ArgvRewritingParser(JSONArgumentParser):
    """Top-level parser that applies a subcommand's rewrite_argv before parsing"""

    def parse_known_args(self, args=None, namespace=None):
        return super().parse_known_args(self._rewrite_for_subcommand(args), namespace)

    def _rewrite_for_subcommand(self, args):
        """Apply the subcommand's rewrite_argv (top-level parser only; argv[0] is the subcommand name)"""
        rewriters = getattr(self, "_argv_rewriters", {})
        if not args or args[0] not in rewriters:
            return args
        subcommand_parser = self._subcommand_parsers[args[0]]
        value_options = {option for action in subcommand_parser._actions if action.nargs != 0
                         for option in action.option_strings}
        return rewriters[args[0]](list(args), value_options)


def build_parser(api) -> JSONArgumentParser:
    """api: dependency gateway handlers use for GitHub calls and PAT lookup (registry.Dependencies)"""
    parser = _ArgvRewritingParser(
        prog="github_cli",
        description="GitHub API CLI for the pro-github skill",
    )
    sub = parser.add_subparsers(dest="command", required=True)
    parser._subcommand_parsers = sub.choices
    parser._argv_rewriters = {}
    for command in load_commands():
        command_parser = sub.add_parser(command.name, help=command.help)
        command.configure(command_parser)
        command_parser.set_defaults(func=functools.partial(command.run, api=api))
        if command.rewrite_argv is not None:
            parser._argv_rewriters[command.name] = command.rewrite_argv
    return parser
