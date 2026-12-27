"""PR subcommands: create, list, edit, detailed verdict, comment, close, reopen, merge."""
from __future__ import annotations

import sys
from pathlib import Path

from common.emit import emit
from common.gh_client import GitHubAPIError
from common.listing import DEFAULT_LIST_LIMIT, limit_to_fetch, listing_payload
from common.code_consult_record import EXAMPLE_LINE
from pro_github import merge_gate
from pro_github.registry import Command
from pro_github.responses import add_body_file_arguments, api_error, merge_body_file_argument, missing_pat


def _preflight_head_branch(args, api, pat) -> int | None:
    """Pre-check the head branch: garbled text > exists on origin. Response code on a problem, otherwise None (#938)"""
    owner, _, branch = args.head.rpartition(":")
    if "\ufffd" in branch:
        return emit({
            "ok": False,
            "code": "head_branch_truncated",
            "error": f"the head branch name was cut in the middle of a character: {branch}",
            "next": "read the branch name again with git branch --show-current and pass it as head",
        })
    # A fork's (other owner's) branch cannot be seen through this repo's API, so skip the check
    if owner and owner != args.owner:
        return None
    try:
        sha = api.get_branch_head(args.owner, args.repo, branch, pat)
    except GitHubAPIError:
        return None
    if sha is None:
        return emit({
            "ok": False,
            "code": "head_branch_not_on_origin",
            "error": f"the head branch is not on origin: {branch}",
            "next": f"run git push -u origin {branch}, then call again",
        })
    return None


_CREATE_PR_USAGE = "create-pr <owner> <repo> <title> <body_file> --head <branch> --base <branch> (or --title, --body-file)"


def move_title_option_to_positional(argv: list, value_options: set) -> list:
    """create-pr argv: --title T > T in the title slot (third positional), so the title stays a required positional
    (an optional positional would swallow later positionals on Python < 3.12)"""
    for position, token in enumerate(argv):
        if token == "--title" and position + 1 < len(argv):
            title, rest = argv[position + 1], argv[:position] + argv[position + 2:]
            break
        if token.startswith("--title="):
            title, rest = token.split("=", 1)[1], argv[:position] + argv[position + 1:]
            break
    else:
        return argv
    # Insert after owner and repo: count positionals, skipping option values
    positional_count, skip_next = 0, False
    for position, token in enumerate(rest):
        if skip_next:
            skip_next = False
        elif token in value_options:
            skip_next = True
        elif not token.startswith("-"):
            positional_count += 1
            if positional_count == 3:  # subcommand name, owner, repo
                return rest[:position + 1] + [title] + rest[position + 1:]
    return rest + [title]


def _resolve_head_and_base(args) -> int | None:
    """Merge positional and --head/--base into one > args.head·args.base. Response code on a problem, otherwise None"""
    if args.body_file_option and args.body_file:
        # With --body-file, the positionals after the title are head and base (one slot to the left)
        args.head_positional, args.base_positional = args.body_file, args.head_positional
        args.body_file = None
    args.head = args.head_option or args.head_positional
    args.base = args.base_option or args.base_positional
    usage = _CREATE_PR_USAGE
    if not args.head or not args.base:
        return emit({"ok": False, "code": "missing_argument", "error": "head and base branches are required", "usage": usage})
    # Branch names have no spaces: a space means the title landed in the head slot (order error)
    if any(character.isspace() for character in args.head + args.base):
        return emit({"ok": False, "code": "argument_order",
                     "error": f"head/base contains spaces; the argument order is wrong (head={args.head!r}, base={args.base!r})",
                     "usage": usage, "next": "the title goes third and the body file fourth; pass branches with --head and --base"})
    return None


def cmd_create_pr(args, api) -> int:
    invalid = _resolve_head_and_base(args)
    if invalid is None:
        invalid = merge_body_file_argument(args, _CREATE_PR_USAGE)
    if invalid is not None:
        return invalid
    pat = api.get_github_pat(args.owner, args.repo)
    if not pat:
        return missing_pat()
    blocked = _preflight_head_branch(args, api, pat)
    if blocked is not None:
        return blocked
    body_path = Path(args.body_file)
    body = body_path.read_text(encoding="utf-8") if body_path.exists() else ""
    try:
        result = api.create_pull_request(args.owner, args.repo, args.title, body, args.head, args.base, pat)
        return emit({
            **result,
            "summary": f"created PR #{result.get('number')}",
            "next": f"list-prs {args.owner} {args.repo}",
        })
    except GitHubAPIError as e:
        return api_error(e)


def cmd_list_prs(args, api) -> int:
    pat = api.get_github_pat(args.owner, args.repo)
    if not pat:
        return missing_pat()
    try:
        prs = api.list_pulls(args.owner, args.repo, pat, args.state, limit=limit_to_fetch(args.limit))
        return emit(listing_payload("prs", prs, args.limit, f"{args.owner}/{args.repo} {args.state} PRs"))
    except GitHubAPIError as e:
        return api_error(e)


def _load_release_body():
    """The release skill's body guard, loaded only when a body is being replaced (#2427)"""
    scripts = str(Path(__file__).resolve().parents[4] / "pro-changelog-deploy" / "scripts")
    if scripts not in sys.path:
        sys.path.append(scripts)
    import release_body
    import release_notes
    return release_body, release_notes


def cmd_update_pr(args, api) -> int:
    pat = api.get_github_pat(args.owner, args.repo)
    if not pat:
        return missing_pat()
    body = None
    merge_body_file_argument(args, "", is_required=False)
    if args.body_file:
        body_path = Path(args.body_file)
        body = body_path.read_text(encoding="utf-8") if body_path.exists() else None
        if body is None:
            return emit({
                "ok": False,
                "code": "body_file_not_found",
                "error": f"body file for the update not found: {args.body_file}",
                "path_attempted": str(body_path.resolve()),
            })
    # Do not PATCH when there is nothing to change
    if args.title is None and body is None and args.state is None:
        return emit({
            "ok": False,
            "code": "nothing_to_update",
            "error": "nothing to change (need one of --title/--body-file/--state)",
        })
    if body is not None:
        release_body, release_notes = _load_release_body()
        try:
            body = release_body.prepare_update_body(
                body, lambda: api.get_pull_detail(args.owner, args.repo, args.number, pat),
                lambda: api.get_repo_file_text(args.owner, args.repo, "version.yml", pat),
                is_body_replaced=args.is_body_replaced, does_merge_any_pull=False)
        except release_notes.NotesRefused as refused:
            return emit({"ok": False, "code": refused.code, "error": refused.reason, "next": refused.next_step})
        except GitHubAPIError as e:
            return api_error(e)
    try:
        result = api.update_pull_request(
            args.owner, args.repo, args.number, pat,
            title=args.title, body=body, state=args.state,
        )
        return emit({**result, "summary": f"updated PR #{args.number}"})
    except GitHubAPIError as e:
        return api_error(e)


def cmd_get_pr(args, api) -> int:
    pat = api.get_github_pat(args.owner, args.repo)
    if not pat:
        return missing_pat()
    try:
        pr = api.get_pull_detail(args.owner, args.repo, args.number, pat)
        # unknown/None while mergeable_state is not computed yet — the agent decides whether to re-query
        state = pr.get("mergeable_state")
        if pr.get("merged"):
            verdict = "merged"
        elif pr.get("state") == "closed":
            verdict = "closed"
        elif state in (None, "unknown"):
            verdict = "computing"
        elif state in ("clean", "unstable", "has_hooks"):
            verdict = "mergeable"
        else:  # dirty, blocked, behind, draft
            verdict = "blocked"
        return emit({
            "pr": pr,
            "verdict": verdict,
            "summary": f"PR #{args.number} {pr.get('head')} -> {pr.get('base')} {pr.get('state')} / mergeable_state={state} → {verdict}",
        })
    except GitHubAPIError as e:
        return api_error(e)


def cmd_add_pr_comment(args, api) -> int:
    pat = api.get_github_pat(args.owner, args.repo)
    if not pat:
        return missing_pat()
    missing = merge_body_file_argument(args, "add-pr-comment <owner> <repo> <number> <body_file> (or --body-file <file>)")
    if missing is not None:
        return missing
    body_path = Path(args.body_file)
    if not body_path.exists():
        return emit({"ok": False, "code": "body_file_not_found", "error": f"{args.body_file} not found"})
    body = body_path.read_text(encoding="utf-8")
    try:
        # A PR is an issue in the GitHub API, so the comment goes to issues/{n}/comments
        result = api.add_comment(args.owner, args.repo, args.number, body, pat)
        return emit({**result, "summary": f"added a comment to PR #{args.number}"})
    except GitHubAPIError as e:
        return api_error(e)


def cmd_close_pr(args, api) -> int:
    pat = api.get_github_pat(args.owner, args.repo)
    if not pat:
        return missing_pat()
    try:
        result = api.update_pull_request(args.owner, args.repo, args.number, pat, state="closed")
        return emit({**result, "summary": f"closed PR #{args.number}"})
    except GitHubAPIError as e:
        return api_error(e)


def cmd_reopen_pr(args, api) -> int:
    pat = api.get_github_pat(args.owner, args.repo)
    if not pat:
        return missing_pat()
    try:
        result = api.update_pull_request(args.owner, args.repo, args.number, pat, state="open")
        return emit({**result, "summary": f"reopened PR #{args.number}"})
    except GitHubAPIError as e:
        return api_error(e)


def cmd_merge_pr(args, api) -> int:
    pat = api.get_github_pat(args.owner, args.repo)
    if not pat:
        return missing_pat()
    reason = (args.reason or "").strip()
    try:
        gate = merge_gate.check(api, args.owner, args.repo, args.number, pat)
        if gate["is_missing"] and not reason:
            return emit({
                "ok": False,
                "code": "code_consult_missing",
                "verdict": "not_merged",
                "summary": f"PR #{args.number} is not merged: this repository asks for a code-consult record and neither the PR text nor a comment has one",
                "next": f"run pro-code-consult check and add '{EXAMPLE_LINE}' with update-pr, "
                        "or merge-pr --reason '<why it is not needed>' (posted on the PR)",
            })
        result = api.merge_pull_request(
            args.owner, args.repo, args.number, pat,
            merge_method=args.method, commit_title=args.title, commit_message=args.message,
        )
        warnings = list(gate["warnings"])
        if gate["is_missing"] and result.get("merged"):
            try:
                api.add_comment(args.owner, args.repo, args.number, f"Merged without a code-consult record: {reason}", pat)
            except GitHubAPIError as error:
                warnings.append(f"merged, but the reason could not be posted on the PR: {error}")
        return emit({
            **result,
            **({"warnings": warnings} if warnings else {}),
            "verdict": "merged" if result.get("merged") else "not_merged",
            "summary": f"merged PR #{args.number} ({args.method})",
        })
    except GitHubAPIError as e:
        # 405: cannot merge (conflict/failed checks/draft), 409: sha mismatch, 422: rebase not allowed
        verdict = {405: "not_mergeable", 409: "sha_mismatch", 422: "method_not_allowed"}.get(
            e.status_code, "error"
        )
        return emit({
            "ok": False,
            "code": e.answer_code,
            "verdict": verdict,
            "error": str(e),
            "summary": f"PR #{args.number} merge failed: {verdict}",
        })


# ── Arguments ──

def _configure_create_pr(parser) -> None:
    parser.add_argument("owner")
    parser.add_argument("repo")
    parser.add_argument("title")
    # Listed for --help only: the CLI moves --title into the title slot before parsing
    parser.add_argument("--title", dest="title_option", default=None, metavar="TITLE",
                        help="PR title (instead of the title positional)")
    add_body_file_arguments(parser)
    # The 6 positional arguments are often in the wrong order, so flags are accepted too (flags win)
    parser.add_argument("head_positional", nargs="?", metavar="head")
    parser.add_argument("base_positional", nargs="?", metavar="base")
    parser.add_argument("--head", dest="head_option", default=None, metavar="BRANCH", help="head branch (owner:branch for a fork)")
    parser.add_argument("--base", dest="base_option", default=None, metavar="BRANCH", help="base branch")


def _configure_list_prs(parser) -> None:
    parser.add_argument("owner")
    parser.add_argument("repo")
    parser.add_argument("--state", choices=["open", "closed", "all"], default="open")
    parser.add_argument("--limit", type=int, default=DEFAULT_LIST_LIMIT, help="max count (0 for all)")


def _configure_update_pr(parser) -> None:
    parser.add_argument("owner")
    parser.add_argument("repo")
    parser.add_argument("number", type=int)
    add_body_file_arguments(parser)
    parser.add_argument("--title")
    parser.add_argument("--state", choices=["open", "closed"])
    parser.add_argument("--replace-body", dest="is_body_replaced", action="store_true",
                        help="send the text as the whole body: no merging into the release notes block, no refusal")


def _configure_get_pr(parser) -> None:
    parser.add_argument("owner")
    parser.add_argument("repo")
    parser.add_argument("number", type=int)


def _configure_add_pr_comment(parser) -> None:
    parser.add_argument("owner")
    parser.add_argument("repo")
    parser.add_argument("number", type=int)
    add_body_file_arguments(parser)


def _configure_close_pr(parser) -> None:
    parser.add_argument("owner")
    parser.add_argument("repo")
    parser.add_argument("number", type=int)


def _configure_reopen_pr(parser) -> None:
    parser.add_argument("owner")
    parser.add_argument("repo")
    parser.add_argument("number", type=int)


def _configure_merge_pr(parser) -> None:
    parser.add_argument("owner")
    parser.add_argument("repo")
    parser.add_argument("number", type=int)
    parser.add_argument("--method", choices=["merge", "squash", "rebase"], default="merge")
    parser.add_argument("--title", help="merge commit title")
    parser.add_argument("--message", help="merge commit body")
    parser.add_argument("--reason", help="why a PR without the code-consult record is merged anyway; posted on the PR")


COMMANDS = [
    Command(name="create-pr", help="create a PR", run=cmd_create_pr, rewrite_argv=move_title_option_to_positional,
            configure=_configure_create_pr),
    Command(name="list-prs", help="list PRs", run=cmd_list_prs,
            configure=_configure_list_prs),
    Command(name="update-pr", help="update a PR", run=cmd_update_pr,
            configure=_configure_update_pr),
    Command(name="get-pr", help="PR details (mergeable_state, ...)", run=cmd_get_pr,
            configure=_configure_get_pr),
    Command(name="add-pr-comment", help="add a comment to a PR", run=cmd_add_pr_comment,
            configure=_configure_add_pr_comment),
    Command(name="close-pr", help="close a PR", run=cmd_close_pr,
            configure=_configure_close_pr),
    Command(name="reopen-pr", help="reopen a PR", run=cmd_reopen_pr,
            configure=_configure_reopen_pr),
    Command(name="merge-pr", help="merge a PR", run=cmd_merge_pr,
            configure=_configure_merge_pr),
]
