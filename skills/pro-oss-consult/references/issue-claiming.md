# Issue claiming playbook (how contributors take an issue)

Basis: the CONTRIBUTING files, bot source and bot config of about 40 projects and tools, read directly
(pandas, Zulip, Kubernetes Prow, Rust triagebot, Mozilla BugBot, React, scikit-learn, ESLint, Django, Flutter, NumPy,
matplotlib, TypeScript, freeCodeCamp, Apache Airflow, OWASP BLT, Open Library, Palisadoes, and the reusable Actions and Apps
listed below). **Numbers are as of the research date (2026-12-15).** Add the date when you quote them, and open the source again
before you quote a number as current: these policies change (Airflow dropped assignment entirely in March 2026).

Use this document to decide **which claiming model fits the repo and whether to recommend one at all**. How to install
projectops' own `/assign` workflow is in `remediation.md` "When adding issue claiming"; do not repeat it in the report.

## Why claiming exists, and what it costs

Claiming stops two people fixing the same issue. It costs maintainer attention and it can turn into "cookie licking":
people collect assignments as a badge and never open a pull request. Airflow's stated reasons for dropping assignment
were exactly that, plus claims made by people trying AI-generated fixes who lost interest. Every model below is a trade
between duplicated work and stale claims.

## The four models

| Model | How a contributor takes an issue | Who uses it | What keeps claims fresh |
|---|---|---|---|
| **1. Bot command with limits and auto-release** | A command comment (`/take`, `@zulipbot claim`, `/assign`) and the bot assigns | pandas, Zulip, OWASP BLT, Palisadoes, projectops | Per-person cap, release after a few days with no PR, a warning first |
| **2. Bot command, no limits** | Same command, the bot assigns | Kubernetes (Prow `/assign`), Rust (`@rustbot claim`), Apache Beam (`.take-issue`), Servo | Nothing automatic; humans ask the assignee after a while |
| **3. Comment, then a maintainer assigns, or no assignment needed** | "I'd like to work on this" (sometimes with a plan or proof) | React, scikit-learn, ESLint, Prometheus, OpenTelemetry, Django Trac, Oppia, CircuitVerse | A takeover window written in CONTRIBUTING (48 hours to 4 weeks) |
| **4. No assignment; the PR is the claim** | Open the pull request | NumPy, matplotlib, TypeScript, freeCodeCamp, Spark, Airflow (since 2026-03) | The first or best complete PR is merged; duplicates may be closed |

### Model 1 in detail (the reference implementations)

| | pandas `/take` | Zulip `@zulipbot claim` | projectops `/assign` |
|---|---|---|---|
| Claimable issues | everything except `Needs Triage` · `Needs Discussion` · `Needs Info` · `Closing Candidate` | `help wanted`, unassigned | `good first issue` · `help wanted` |
| Per-person limit | 2 open assignments (members exempt) | 1 until the first PRs are merged (anyone with a commit exempt) | none |
| Release | 7 days with no linked PR or activity | warning after 7 days idle, release 3 days later | 7 days after assignment with no open linked PR, after a reminder |
| Warning before release | no | yes | yes |
| PR from someone not assigned | label `Needs Issue Assignment` + a comment to `/take`; closed only after 14 + 7 idle days | no rule | no bot rule |
| Give back | `/untake` (refused while your PR is open) | `@zulipbot abandon` | `/unassign` |

Other numbers worth citing: OWASP BLT releases after 24 hours with no linked PR (its README says 5 days; check before quoting)
and refuses a new claim while you hold one with no PR. Palisadoes caps claims at 2 across the whole organization and opens `/assign` only to
people with merged code. Mozilla BugBot releases a `good-first-bug` after 2 months idle. Open Library assigns the first person who opens a
ready (non-draft) PR after commenting, and closes PRs whose author never commented.

Sources: [pandas contributing](https://raw.githubusercontent.com/pandas-dev/pandas/main/doc/source/development/contributing.rst) ·
[pandas workflow](https://raw.githubusercontent.com/pandas-dev/pandas/main/.github/workflows/comment-commands.yml) ·
[zulipbot usage](https://raw.githubusercontent.com/zulip/zulip/main/docs/contributing/zulipbot-usage.md) ·
[zulipbot claim.ts](https://raw.githubusercontent.com/zulip/zulipbot/main/src/commands/claim.ts) ·
[OWASP BLT-Action](https://owasp-blt.github.io/BLT-Action) ·
[Palisadoes](https://developer.palisadoes.org/docs/contributor-guide/issues) ·
[Mozilla BugBot rule](https://raw.githubusercontent.com/mozilla/bugbot/master/bugbot/rules/good_first_bug_unassign_inactive.py) ·
[Open Library](https://raw.githubusercontent.com/internetarchive/openlibrary/master/CONTRIBUTING.md)

### Models 2 to 4: sources

[Prow assign plugin](https://raw.githubusercontent.com/kubernetes-sigs/prow/main/pkg/plugins/assign/assign.go) ·
[Kubernetes issue triage](https://kubernetes.dev/docs/guide/issue-triage) (ask the owner after 30 days with no PR) ·
[Rust triagebot](https://forge.rust-lang.org/triagebot/issue-assignment.html) ·
[React](https://raw.githubusercontent.com/reactjs/legacy.reactjs.org/main/content/docs/how-to-contribute.md) (take over after 2 weeks) ·
[scikit-learn](https://raw.githubusercontent.com/scikit-learn/scikit-learn/main/doc/developers/contributing.rst) (2 weeks new, 4 weeks regular) ·
[ESLint](https://raw.githubusercontent.com/eslint/eslint/main/docs/src/contribute/work-on-issue.md) ·
[Prometheus](https://raw.githubusercontent.com/prometheus/prometheus/main/CONTRIBUTING.md) ·
[NumPy](https://raw.githubusercontent.com/numpy/numpy/main/CONTRIBUTING.rst) ·
[matplotlib](https://raw.githubusercontent.com/matplotlib/matplotlib/main/doc/devel/contribute.rst) ·
[TypeScript](https://raw.githubusercontent.com/microsoft/TypeScript/main/CONTRIBUTING.md) ·
[freeCodeCamp](https://raw.githubusercontent.com/freeCodeCamp/contribute/main/src/content/docs/faq.mdx) ·
[Apache Airflow](https://raw.githubusercontent.com/apache/airflow/main/contributing-docs/04_how_to_contribute.rst)

## Which model fits: decide by the owner's goal first

Ask the owner's goal (SKILL.md "Ask before starting") before recommending anything here. The same repo gets different advice.

| Owner's goal · repo | Recommendation | Why |
|---|---|---|
| **Attracting contributors** (community project), outside people already ask for issues or claims go stale | **Model 1: recommend the claim bot** (projectops `/assign`) and write the claim rule in CONTRIBUTING | The demand is there; the bot answers in seconds instead of the maintainer days later, and stale claims free themselves |
| Attracting contributors, but no outside comments yet | **Model 3 now**, one CONTRIBUTING line ("comment that you are working on it; after 2 weeks with no PR anyone may take it over"). Offer the bot as the next step once claims show up | A bot on an empty tracker is noise; seed `good first issue`s first (C4) |
| **Real users** (`product` · `app` · `cli`), maintainers fix most issues themselves | **Model 3 or 4**. Optional bot only for the `help wanted` slice | Users file bugs; few people claim. Duplicate PRs are rare enough to settle by hand |
| **Stars · showcase · portfolio** (promotion or demonstration repo) | **Optional; leaving it out is fine.** Still put one claiming sentence in CONTRIBUTING (model 3 or 4) so a visitor who wants to help knows what to do | The repo is judged on its first screen and proof of value, not on contributor flow. A bot that comments on every claim adds little there |
| Very popular, many drive-by PRs, maintainers cannot review them all | **Model 4** (no assignment, best PR wins) or model 1 with a PR gate | Assignment turned into a badge at this scale (Airflow 2026); reviewing the PR is the real gate |
| No outside contributors, or a `study` repo | **Leave it out.** Say so in one line | Same rule as GOVERNANCE: nothing to coordinate |

Write the choice and its reason in the report's community section (axis C, item C4). If the owner's goal is unknown, give the
recommendation for "attracting contributors" and say it changes if the repo is a showcase.

## What to check whatever the model

1. **CONTRIBUTING says how to take an issue** in one place, with the time after which someone else may take over. A repo with no
   sentence at all is the most common gap; it is a model-3 fix that costs one line.
2. **There is a pool to claim from**: open `good first issue` · `help wanted` issues that are still accepted (C4). No pool, no claiming.
3. **Only one claim mechanism.** Two bots, or a bot plus a CONTRIBUTING rule that says "ask a maintainer", confuse contributors.
4. **Search links point to free issues** (`no:assignee`), as Rust's guide does, so newcomers do not land on taken ones.

## Gaps in projectops `/assign` to mention as suggestions

The projectops bot matches model 1's core (command, label gate, 7-day release, free-form claim hint, owner and bots excluded,
assignment confirmed from the API response). Since the claim-stage update it also has, so do not suggest these again:

- ~~per-person limit~~ — closed: 1 open claim without a linked PR before the first merged PR, 2 after; owner,
  collaborators and members exempt (pandas 2, Zulip 1 for newcomers, Palisadoes 2)
- ~~warning before release~~ — closed: the welcome comment names the release time (UTC), one reminder on day 5
  (Zulip warns at 7 days and releases 3 days later; takanome reminds halfway)
- ~~pin label~~ — closed: `pinned` issues are never reminded or released (takanome `📌 Pinned`, Kubernetes `lifecycle/frozen`)
- ~~claims on issues that are not ready~~ — closed: `needs triage`, `status: on hold`, `status: feedback` block `/assign` (pandas)
- ~~unlimited claim-and-drop~~ — closed: after two releases on the same issue the bot no longer assigns that person there
- ~~stale handling once a PR exists~~ — closed: a claimed PR waiting on its author (draft, changes requested, failing
  checks) with no author commit or comment for 14 days is labeled `stale` and closed 7 days later, releasing the issue;
  a PR waiting on review never goes stale; a PR closed without merge releases the issue at the next daily pass (pandas)
- ~~handling of pull requests from someone not assigned~~ — closed: a PR that links a free claimable issue assigns it to
  the PR author within their limit; otherwise it is labeled `needs issue assignment`, never closed, and gets the issue
  once the other claim is released (pandas `Needs Issue Assignment`, Mozilla BugBot, Open Library; The Odin Project
  rejected auto-closing because it also blocked real small fixes)

No gap from the survey is left open. Do not suggest these again either.

These are suggestions for the repo owner to weigh, not defects of the audited repo. Do not lower its score for them.

## Reusable tools for repos without projectops

| Tool | Command | Defaults | Notes |
|---|---|---|---|
| [takanome-dev/assign-issue-action](https://github.com/takanome-dev/assign-issue-action) | `/assign-me`, `/unassign-me` | 3 per user, 2 per `good first issue` label; release after 7 days, reminder halfway | Pin label, blocks re-claim after release |
| [Issue Assigner (Probot)](https://probot.github.io/apps/issue-assigner) | `@issue-assigner claim` | 1 issue per user | No release |
| [bdougie/take-action](https://github.com/bdougie/take-action) | `.take` (configurable) | none | Blocking labels only |
| [actions/stale](https://github.com/actions/stale) | none | 60 days stale, 7 close | `exempt-all-assignees`, `include-only-assigned`; pairs with a claim bot |
| [GitLab quick actions](https://docs.gitlab.com/user/project/quick_actions) | `/assign me`, `/unassign` | none | GitLab itself tells contributors they need no assignment to start |

Recommend the projectops workflow first when projectops is installed; otherwise one of these is a smaller change than copying files.

## Platform facts the advice depends on

- On GitHub a person without write access cannot assign themselves in the UI, but **anyone who has commented on the issue can be
  assigned** by a token with triage or write access. Every `/take`-style bot relies on this
  ([GitHub docs](https://docs.github.com/en/issues/tracking-your-work-with-issues/using-issues/assigning-issues-and-pull-requests-to-other-github-users)).
  An issue holds at most 10 assignees.
- The add-assignees API **silently ignores** people who cannot be assigned. A bot must check the response (projectops does) or call
  `GET /repos/{owner}/{repo}/issues/{number}/assignees/{user}` first (204 means assignable)
  ([REST docs](https://docs.github.com/en/rest/issues/assignees)).
