---
name: pro-figma
description: "Turn a Figma design into code and verify it matches: enumerate every element and effect as a worklist, download assets, then pixel-compare export vs render. Use for 'implement this Figma design', 'does it match the design'."
---

# Design → code → comparison

## When to use

- 'implement this Figma design', 'convert Figma to code', 'download the Figma assets', 'make the store screenshots', 'are the screenshots the right size for every language'
  (Korean: 'figma 디자인 구현해줘', '시안대로 만들어줘', 'figma 코드로 바꿔줘', 'figma 에셋 받아줘', '아이콘 다운로드')
- 'check it matches the design', 'compare against Figma'
  (Korean: '시안이랑 같은지 확인해줘', '디자인대로 됐는지 봐줘', 'figma 대조해줘')
- 'is a shadow missing?', 'the corners look square', 'the rounding did not apply'
  (Korean: '그림자 빠진 거 없나', '모서리가 각진 것 같은데', '라운드 안 먹었어')

Not for driving the app to find behavior bugs (`pro-agent-test`; the accessibility tree has no shadows, colors or font weights) or for screens with no design (nothing to compare; to explore options or request missing states use `pro-ui-design`). If `PYTHONIOENCODING=utf-8 python3 ~/.projectops/bin/projectops_cli.py ui-design decision` has a decision for this screen, read what was chosen and why before comparing.

Talk to the user in their language (or the configured `language` preference). The absolute rules in `../references/common-rules.md` apply. Arguments: $ARGUMENTS

**You cannot catch it by eye.** A button shipped with three of its four effect lines missing, passed a full-screen golden, and the designer told us after release; value assertions guard only what someone thought to assert. So do both counting and rendering. Translating and counting are one skill (omissions happen while translating; comparison is only an after-the-fact check).

## What you want to do → command → detailed doc

| Goal | Command | Details |
|---|---|---|
| Output locations (evidence folder · asset candidates) | `figma_cli.py get-output-path --title` | Phase 0 |
| Read Figma (screen list → one screen) | `mcp__figma__get_figma_data` | `../references/figma-mcp.md` |
| What does this link point to; what screens are in it | `figma_cli.py screens --file-key [--node]` | `references/design-access.md` |
| Fetch one screen with the saved token (no MCP) · also the design PNG · a past version | `figma_cli.py fetch --file-key --node --dump-dir [--design-dir --scale --version]` | `references/design-access.md` |
| Save the MCP result file as a dump (do not retype 30KB) | `figma_cli.py ingest --source --file-key --node --dump-dir` | `references/design-access.md` |
| Did the design change since the dump was saved? | `figma_cli.py check-fresh --dump` | `references/design-access.md` |
| Save a Figma token (once) | `figma_cli.py token --prompt` · `token --from-env NAME` | `references/design-access.md` |
| List elements · effects · styles without gaps (also per state node: disabled, empty value, zero items) | `figma_cli.py coverage --dump --node` | `references/counting.md` · `../references/design-states.md` |
| Group the assets → download | `figma_cli.py assets` → `mcp__figma__download_figma_images` | `references/assets.md` |
| SVGs using features the renderer drops (filter, style, text, gradientTransform) | `figma_cli.py svg-check --dir` | Phase 2 |
| Compare by property (placement · corners · fills · shadows) · report and pitfall table | `figma_cli.py conform` | `references/comparing.md` |
| Compare by pixels (secondary) | `figma_cli.py diff [--mask-data text,image --dump --node] [--solids] [--rows]` | `references/pixel-compare.md` |
| Store images: specs · per-locale check · compose captions and frames · console upload plan (never submit for review) · landing pages | `figma_cli.py store-specs` · `store-check --dir` · `store-compose --run-dir` (render with `launch_cli.py web script`, then `store-check`) · `store-upload-plan --dir` → `launch_cli.py web upload` → `store-upload-mark` → `store-upload-status` · `store-pages --run-dir` | `references/store-assets.md` (§Composer, §Console upload, §Landing pages) |

## Calling the CLIs

`"{PYTHON}" "{SCRIPTS}/figma_cli.py"` is `python3 ~/.projectops/bin/projectops_cli.py figma` and `"{PYTHON}" "{LAUNCH}/launch_cli.py"` is `python3 ~/.projectops/bin/projectops_cli.py launch` (Windows: `python`; keep `PYTHONIOENCODING=utf-8`). If the entry point is missing or answers `scripts_not_found`, run the fallback block in `../references/script-invocation.md` §Fallback lookup block with `SKILL=pro-figma` and with `SKILL=pro-launch`, and use the printed paths as `{SCRIPTS}` and `{LAUNCH}`. `{PROJECT_ROOT}` is the git root. pro-launch does the capturing (`../pro-launch/SKILL.md`).

## Common rules

- Each command returns one JSON object: decide the next move from `ok`, `code`, `summary`, `next`. The scripts only count, list and render; you make the judgment.
- One screen at a time: the whole file without `--node` returns thousands of items you cannot classify. Shared components before screens.
- Look at effects first, and separately: `effect_counts` → `effects`, one line at a time. The code needs as many shadows as there are indexes `boxShadow[0]` · `[1]` …. Blur (the layer itself blurs) and background blur (what is behind it blurs) are different.
- Every item gets one of three classes: implemented · approximated (reason required) · omitted (reason required). Leave the reason for approximations and omissions in a code comment too.
- Do not download assets into the evidence folder (`run_dir`): use one of `asset_dir_candidates` (files that must be committed); if there are none, ask.
- Captures for comparison are original PNGs (`--keep-format`); the pro-launch default (WebP, 1200 on the long side) blurs the pixels.
- Do not demand a 100% pixel match, add a CI gate by default, or read percentages and blob counts as defect counts.
- The reference is always the design export (download the screen node with `download_figma_images`, `pngScale` matched to the device scale, 3 for a 3x device; `references/comparing.md`, "Getting the design export"). A golden made by the implementer is not a reference.

## Phases

**Phase 0: locations and Figma.** `figma_cli.py get-output-path --title "{screen name}"` returns `run_dir` (dumps, exports, renders, diff images; not tracked) and `asset_dir_candidates` (assets the app uses; tracked). Get Figma at `depth: 2` for the screen list, then fetch the chosen screen without `depth` as a file (a `depth` cut gives no sign it was cut). A link's node-id (`238-1846` → `238:1846`) is not guaranteed to be a screen; if unsure, ask. The design is the reference; this skill never edits Figma.
With a saved token, start every link with `screens` and follow `link_kind` and `next`, then `fetch` (REST, no MCP) or `ingest` the MCP result file; `check-fresh` before building and before comparing (`design_changed` → fetch again and recount). **Never paste, read or print a token yourself and never ask for one in the chat**; on `figma_token_missing` or `figma_token_rejected` ask the user which `options` to take. Read `references/design-access.md` before the first of these calls.

**Phase 1: classify everything.** `figma_cli.py coverage --dump {dump file} --node {node id}`: classify elements (`elements`: is it on screen), effects (`effects`: not a single line missing) and styles (`items`) without leaving any out; `styles_resolved` says how many references resolved. Run it for every state node, and pass states the design does not have on as things to request.

**Phase 2: download the assets.** `get_figma_data` gives no images. Run `figma_cli.py assets --dump {dump file} --node {node id}`, pass the returned `nodes` as is to `download_figma_images`, `localPath` the absolute chosen asset folder. Afterwards check `rename_me`, `certain: false`, 0-byte files and the count, run `svg-check --dir {asset folder}`, and sweep every `fill`/`stroke` for colors not in the tokens. `baked_effect` items and the rest: `references/assets.md`.

**Phase 3: translate.** The classification table is the worklist. Use existing tokens and components first (`references/conversion.md`); what the framework cannot take as is (inner shadow, glow): `references/framework-gaps.md`.

**Phase 4: compare by property, before pixels.** Run `check-fresh` first; a changed design makes every finding meaningless.
`figma_cli.py conform --dump {dump} --render {app render.png} --node {screen node id}` with optional `--check corners,fills,shadows`, `--fail-on high` (exit code 1 at that level or above; default none), `--mask-top 59 --mask-bottom 21` (OS-drawn status bar and home indicator) and `--mask-node {id}` (a photo placeholder that data fills).
Findings are definite statements, such as `[high] … top-left r=16 → the render is square`; placement is checked first, and a shifted box's corners are not judged. When a corner comes out square, do not set the radius again: check whether a child covers it (Flutter `clipBehavior: Clip.antiAlias`, CSS/RN `overflow: hidden`). An `INSTANCE` with only a `componentId` and no style: fetch the component node separately (`references/comparing.md`).

**Phase 5: compare by pixels (secondary).** Render at the same logical size, safe area and content as the design (`references/rendering.md`):
`launch_cli.py render snapshot --root {repo}`, then `render run --root {repo} --cmd "{render command}" --collect "{render output glob}" --cleanup {temp folder}`, or straight from a device with `app shot --device "$DEV" --keep-format --out render` (borrow it with `device acquire`, release when done), or `web shot --keep-format --out render`. Then
`figma_cli.py diff --render {app render.png} --design {design export.png} --out {diff.png} --mask-top {status bar height} --mask-bottom {home indicator height}`.
Screens that show data: put the design's own texts and images into the mock data first and leave out only what mock data cannot reproduce (`--mask-data text,image --dump {dump} --node {screen node id}`, `--mask-node {id}` for a gray placeholder). A low percentage is not a pass: open every blob. Details, `--solids`, `--rows`, `shift_probe`, `--bg`: `references/pixel-compare.md`.

**Phase 6: components separately at 3x.** Shadows, glows and 1px borders vanish on a full screen at 1x, and the pro-launch browser is fixed at 1x: for 3x run temporary render code with `render run` (`references/rendering.md`).

**Phase 7: report.** Omissions and approximations first, then property comparison, pixel comparison last. Write values so they can be recounted (coordinates, size, mean difference) and record the node id you compared against. Format and pitfall table: `references/comparing.md`.

## Shared references

| Document | Read when |
|---|---|
| `references/design-access.md` | Phase 0: link kinds, `fetch`, `ingest`, `check-fresh`, saving a token |
| `references/failure-codes.md` | Any `ok: false` or unknown `code`: next action per code (token, dump, ingest, render, store-*) |
| `../references/common-rules.md` | Always, at start: absolute rules, confirmation gates, issue state, push |
| `../references/agent-conduct.md` | A tool is missing or you are about to say it cannot be done |
| `../references/sensitive-info.md` | Right before saving an artifact or posting to GitHub: masking table |

## Customize

Language, tone and rules: `../references/preferences.md` (run its snippet once at the start with `SKILL_ID=pro-figma`). Keys here: `language`, `tone`, `rules`. Preferences change presentation only; approval gates, secret protection and `--dry-run` stay.
