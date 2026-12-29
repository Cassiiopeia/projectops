# Capture requests and keep an umbrella issue

> When to read: a lead (or anyone) has a list of asks from chat, a call or a file that must become issues, or several issues
> belong to one goal and someone needs to see their state in one place. The rules of a single issue stay in
> `../../references/issue-driven-work.md`; one issue written by hand stays in `../../references/issue-creation.md`.

Commands are `PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/github_cli.py" <subcommand> ...` as in `SKILL.md`.

## When

- **Capture** as soon as asks pile up in a session: more than two asks, asks spread over several workers, or a session that may
  break. Chat is not a record; a captured ask survives the session.
- **Keep an umbrella** when one goal spans three or more issues, or several agents work on its parts. Refresh it after each
  child milestone (a child closed, a decision asked or made), and before you report progress to the owner.

## Capture

```bash
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/github_cli.py" capture {owner} {repo} "{requests file}"
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/github_cli.py" capture {owner} {repo} "{requests file}" --apply [--umbrella {parent}] [--assignees "{ASSIGNEE}"]
```

1. Write the requests file (format below), one entry per ask, in the owner's words. Split loose talk into asks yourself.
2. Run it **without** `--apply`: nothing is written. `plan` lists each request as `new issue: <title>` or
   `extends #N with a comment` with the reason (match score and the matched title). `requests[]` holds each new issue's
   `body`, `labels` and `hints`, and each extension's `comment`.
3. Show the plan to the owner and file only after their yes (the approval gate of `issue-creation.md`; under its auto-approval
   setting show the plan and go on). Change the file when they disagree: `extends: N` links an ask they know is a duplicate,
   `new: yes` files one the check took for a duplicate.
4. Run the same command with `--apply`. Each written entry gets `number` and `url` (new) or `comment_url` (extended).
   A rerun skips what is already captured (a hidden marker per request: in the body of an open or recently closed issue,
   or in a comment of the issue it extends), so after a partial failure, a network error included, just run it again.

**Duplicate check**: every request is compared with the open issues, the 50 most recently closed ones and a title search
for its own words. The score is the share of the shorter title's words found in the other (emoji and `[tags]` ignored).
A duplicate needs 0.6 or more and three shared words, or every word of the shorter title.

| Best match | What capture does |
|---|---|
| An open issue | **extends** it: one comment with the new ask (the owner's words and the Done when lines it adds). The issue body is never edited, so nobody's text is overwritten and the gate of that issue changes only when its worker merges the lines |
| An earlier request of the same file | extends the issue that request files |
| Only a closed issue | files a new issue that links the closed one (a closed issue is not reopened or extended) |
| Only related titles (0.25 or more, two shared words) | files a new issue and lists them as related |

**New issue body**: the repo's own template (`.github/ISSUE_TEMPLATE/` on the default branch, by type) gives the title tag
and the section headings, so a Korean template gives Korean headings. The first section holds the owner's words as a quote
and the related issues; the Done when section holds the lines, each naming its proof (a line without one gets the type's
default: bug `log`, design `screenshot`, QA `test`, others `output`, and a hint). Placeholder sections are left out;
fill them later with `update-issue` when `hints` asks for them (a bug wants steps and a log).
The template's default labels apply; the assignee is only what you pass with `--assignees`.

### Requests file

Markdown: a `##` heading per request. Under it `key: value` lines set fields, `-` lines are Done when lines,
and any other line (a `>` quote or plain text) is the owner's words. A `-` line outside any heading is a request with only a title.

```markdown
## Full uninstall removes every file
type: feature
category: Installer
> Uninstall has to remove everything, config, caches, the service.
- After uninstall no app files remain on macOS and Windows (proof: output)

## Ollama import bug with big models
type: bug
extends: 3
> It still stops at about 60 percent for big models.
- A 70B model import finishes (proof: log)

- Hide terminal windows on Windows
```

JSON (a `.json` file, or text starting with `[` or `{`): a list, or `{"requests": [...]}`, of objects with
`title` (required), `words`, `type`, `category`, `done_when` (list), `related` (issue numbers), `labels`, `extends`, `new`.

Types: `bug`, `feature-request`, `feature` (default), `improvement`, `design`, `qa`. A title that already starts with an
emoji or `[tag]` is kept as written.

## Umbrella

```bash
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/github_cli.py" umbrella {owner} {repo} {parent} --add {child} {child} {child}
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/github_cli.py" umbrella {owner} {repo} {parent} --refresh [--dry-run]
```

- The parent is an existing issue (write its goal yourself, or capture it first). `--add` attaches children; `capture --umbrella {parent}`
  attaches everything it filed or extended in the same run.
- Children are **GitHub sub-issues** where the repo has them (`mode: sub_issues`). Where the sub-issues API answers 404,
  they are a **task list** inside the block instead (`mode: task_list`), which GitHub also counts as progress.
- The table sits between `<!-- projectops:umbrella-status:start -->` and `<!-- projectops:umbrella-status:end -->` in the
  parent body. Only that block is rewritten; text above and below it stays as it is. Do not edit inside it. A marker counts only when it is alone on its line outside code.
- Columns: child, title, state, owner (assignees, else an `Owner:` or `Agent:` line in the child body), proof (what
  `issue-proof` answers for the child: `proven`, or `N of M lines proven` with the other line states counted as it names
  them), blocker (the newest open `Decision needed:` or a `Blocker:` line; a later `Decision made:` clears it).
- Every call rebuilds the table; when nothing changed it writes nothing (`code: unchanged`). `--dry-run` shows `table` and
  `previous_table` and writes nothing. `--refresh` only makes the command read clearly.
- `failed_steps` names children that could not be attached (for example a number that does not exist, or a child that already has another parent); fix that
  on GitHub or leave it out, then run again.
