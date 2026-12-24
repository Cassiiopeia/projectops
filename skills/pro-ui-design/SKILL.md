---
name: pro-ui-design
description: "Show UI mockups on a local URL so a person can compare, press and pick: layouts, animations, linked multi-screen prototypes in the repo's real design. Then build it, post it to an issue, or request a designer. Use for 'show me mockups', 'request a design'."
---

# UI design: see it, pick it, or ask a designer

## When to use

- "Show me a few mockups", "compare these layouts", "try some animations", "let me press through this flow" (Korean: '시안 몇 개 보여줘', '애니메이션 시안 보여줘', '이 흐름 눌러 보게 해줘')
- "Post the mockup to the issue" (Korean: '시안 캡처해서 이슈에 올려줘')
- "Request a design", "send this to the designer", "ask them to draw the empty and error screens too" (Korean: '디자인 요청해줘', '디자이너한테 보낼 거 만들어줘')
- A brainstorm reaches a question that is easier to see than to read.

| Situation | Skill |
|---|---|
| No Figma design yet: decide what it looks like, or ask for one | **this one** |
| A Figma design exists: move it into code and compare | `pro-figma` |
| Find bugs by running the real thing | `pro-agent-test` |

Talk to the user in the user's language (or the configured `language` preference). Apply the **absolute rules** in `../references/common-rules.md`.

**You make the mockups and every judgment.** The scripts only run the server, gather facts and capture. Their output is never the design.

## Goal → command → details

Every command is `PYTHONIOENCODING=utf-8 python3 ~/.projectops/bin/projectops_cli.py ui-design <command>` (add `--root <project>` if the shell left the project). All output is JSON with `next`; follow it.

| Goal | Command | Details |
|---|---|---|
| Start or resume a session; get the URL, folders and project notes | `start --title "<screen>" [--issue N] [--open]` | Step 1 |
| Find where after a lost context | `status` | |
| Several screens or agents in one repo | Add `--title "<screen>"` to `status`, `check`, `choices`, `capture`, `decide`, `stop` | Without it they use the last session started in this project |
| Find this project's design files · save them | `tokens` · `tokens --save` | `references/fidelity.md` · `references/project-profile.md` |
| Check a mockup before showing it | `check [--screen F]` | `references/fidelity.md` |
| Motion, press and drag, screens that affect each other | `UIDesign` in the mockup | `references/motion.md` |
| Address that opens from outside this computer | `share [--install yes\|no]` | `references/sharing.md` |
| Option, language and condition switches on the page | `UIDesign.declare` in the mockup | `references/switch-bar.md` |
| Read browser clicks | `choices` | Step 3 |
| PNG (page or per option) · GIF of steps | `capture ...` | `references/sharing.md` |
| Record the decision · read it later | `decide --choice b --reason "..."` · `decision` | Step 4 |
| Settings | `config show\|set\|options` | `../references/config-rules.md` §7 |
| Stop the server (mockups stay) | `stop` · `stop --all` for every session here | |
| Design request for a designer | board and friends | `references/design-request.md` (read only then) |
| Design request: list states, capture slots, states that cannot be rendered | `launch_cli.py get-output-path --skill ui-design` · `ascii --spec` | `references/states-and-capture.md` (read with design-request.md) |
| Design request: alternatives, copy, UI elements, must-keep rules | `copy-lint` | `references/content.md` (read with design-request.md) |
| Design request: assemble the board, publish to an issue | `board` · `rewrite-images` | `references/publishing.md` (read with design-request.md) |

If that entry point is missing, or returns `scripts_not_found` or `bad_args` listing skills without `ui-design` (an older copy; a direct call updates it), find the scripts with the fallback block in `../references/script-invocation.md` §Fallback lookup block (`SKILL=pro-ui-design`), and call `ui_design_cli.py` directly.

## The flow

Issue work: the mockups go on the issue before code, and do not count as proof (`../references/issue-driven-work.md`).

### 1. Start

`start` returns `url`, `screens_dir`, `project_profile` and the configured `defaults`. The same title resumes the same mockups, even on a later day. Read the notes if they exist. If they do not, or `changed_files` is not empty, follow `next`. Ask only what changes the mockup; a request with enough detail needs no questions.

### 2. Make the mockup

- Write a new HTML file into `screens_dir` with your file tool. A fragment gets the shared frame; `<!DOCTYPE html>` stays as written. Never overwrite an earlier file: `layout.html`, then `layout-v2.html`.
- **Make it look like this product.** Real tokens, real fonts, the repo's components. Pick the fidelity per question (`references/fidelity.md`).
- Ask the question on the page. Show 2 to 4 options that truly differ. Use real content, not lorem ipsum.
- Things that move or respond must really move and respond. Comparing motion or testing a flow: `references/motion.md`. Build as much of the interaction as the decision needs.
- **Fixed device size.** Draw a phone at fixed pixels (for example 393x852), never `100vh`/`100dvh`. Keep the first state readable: controls visible, badges outside the device screen, no large empty area.
- **Wide page = Desktop page.** A board that puts several real-size phones side by side is wider than Phone and Tablet: add `<meta name="ui-design-device" content="desktop">` so the viewer opens it on Desktop, or use `.ui-options`. The viewer warns when a page is wider than the selected device.
- **One top bar, real places.** Declare options, languages and conditions, put each option inside the real screen where it would really appear, and name the recommended one with one short reason (`references/switch-bar.md`).
- Draw pictures from the product's own parts and brand colors, not generic icons; follow its spacing and type.
- Sample data only (`user@example.com`, `010-0000-0000`): the mockup can be opened from outside.
- Run `check`. Fix what it finds or say why it stays.

### 3. Show it and wait

Run `share`, then give both full addresses (they have the key): this computer (`local_url`) and **opens from outside** (`outside_url`; word it that way in any language, not "opens on your phone"), say in one line what is on the page, and **end your turn**. `install_needs_consent`: ask the user with `ask_user`, then `share --install yes|no`. `install_declined` or a failed share: give the local address only and show captures. The url answers `302` with an empty body (it turns the key into a cookie); check a running server with `liveness_check` from `start`, not `curl` on the url. New files appear in the open tab by themselves; earlier ones stay in its list.

**If there is no outside address and the user cannot open localhost** (remote session such as Remote Control): do not hand over only a URL. `capture` it, open the image with Read so it shows in the conversation, and offer to post it to the issue.

Next turn: the terminal reply decides. `choices` adds what was clicked; a click alone never starts work. Reply changed something: write a new file and show it again.

### 4. Decide, then branch

When it is settled, run `decide`. Later skills read it, so nobody asks again. Add one line under `## Decisions` in the project notes if they exist.

| Next | Do |
|---|---|
| Build it | Implement from the mockup and `tokens.css`. Stop here if the user only wanted to see options |
| Post to an issue | `references/sharing.md`. **Get approval first** (`../references/approval-and-questions.md`) |
| Cannot decide, or "ask the designer" | `references/design-request.md`. Mockups you showed become its alternatives |

`decide` closes the outside address. Then `stop` when nothing is left to show. Another session in this repo may belong to another agent: use `--all` only if you know it is yours. The server also stops itself when idle.

## What to tell the user

- Say what each image is: HTML mockup, real code render, or real capture.
- HTML is a reproduction, not a pixel match. Native motion in a browser is an approximation; the final feel needs a real device.
- A linked prototype is fake behavior. It settles flow and screens, and proves nothing about the real server, push or login.
- No design files found: say the mockup uses a neutral theme.

## Failure → next action

| code | Action |
|---|---|
| `install_needs_consent` | Ask with `ask_user`, then `share --install yes` or `no` |
| `install_declined` | Do not ask again; show captures |
| `not_sample_data` | Replace the values in `findings` files with sample ones, `share` again |
| `rate_limited` · `no_tunnel_url` · `outside_link_not_verified` · `not_answering` | `share` once more later; meanwhile show captures |
| `server_start_failed` | Read `log_tail`, fix it, run `start` again |
| `port_changed: true` | Give the new URL; an open tab will not follow |
| `no_session` · `server_stopped` | `start` with the same title: same mockups, and the same URL when the port is free |
| `screen_not_found` · `option_not_found` | Use a name from `screens`, or a `data-choice` value from the mockup |
| `browser_missing` · `pillow_missing` | Ask, then `launch_cli.py web setup`. Otherwise describe the mockup and give the URL |
| `step_failed` · `bad_steps` | Fix that step in the steps file (`references/sharing.md`) |
| `bad_option_value` · `unknown_option` | `config options` lists names and values |

## Shared references

| Document | Read when |
|---|---|
| `../references/common-rules.md` | Always, at start: absolute rules, confirmation gates, issue state, push |
| `../references/agent-conduct.md` | When a tool is missing or you are about to say it cannot be done |
| `../references/sensitive-info.md` | Right before saving an artifact or posting to GitHub: masking table, self-review |
| `../references/evidence-attach.md` | When attaching screenshots, logs or results to an issue or comment |

## Customize

Your own language, tone and rules apply: see `../references/preferences.md`. Read them once at the start with `SKILL_ID=pro-ui-design`.
Keys for this skill: the common `language`, `tone`, `rules` only. Behavior is under `config`; project knowledge is in `references/project-profile.md`.
Preferences change presentation only; approval gates and secret protection stay in force.
