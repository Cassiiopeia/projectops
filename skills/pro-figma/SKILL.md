---
name: pro-figma
description: "Turn a Figma design into code and verify it matches: enumerate every element and effect as a worklist, download assets, then pixel-compare export vs render. Use for 'implement this Figma design', 'does it match the design'."
---

# Design → code → comparison

## When to use

- 'implement this Figma design', 'build it like the design', 'convert Figma to code', 'download the Figma assets', 'download the icons'
  (Korean: 'figma 디자인 구현해줘', '시안대로 만들어줘', 'figma 코드로 바꿔줘', 'figma 에셋 받아줘', '아이콘 다운로드')
- 'check it matches the design', 'see if it follows the design', 'compare against Figma'
  (Korean: '시안이랑 같은지 확인해줘', '디자인대로 됐는지 봐줘', 'figma 대조해줘')
- 'make the store screenshots', 'check the store images', 'are the screenshots the right size for every language'
- 'is a shadow missing?', 'the corners look square', 'the rounding did not apply'
  (Korean: '그림자 빠진 거 없나', '모서리가 각진 것 같은데', '라운드 안 먹었어')
- Driving the app to find behavior bugs is pro-agent-test. Works with React, Flutter and React Native alike.

Talk to the user in their language (or the configured `language` preference).

**You cannot catch it by eye.** A button shipped with the inner three of its four effect lines missing. It passed a full-screen golden,
and the designer told us **after** release. Value assertions also guard only what someone thought to assert. So do both **counting** and **rendering**.
Translating and counting are one skill (omissions happen while translating; comparison is only an after-the-fact check).

Use it when: building a screen from a design (start by counting) · right after building, before release · pinning down what "this looks different" means ·
reusing existing assets or components. **Do not use it for**: driving the app to find behavior bugs (`pro-agent-test`; the accessibility tree has no
shadows, colors or font weights), or screens with no design (nothing to compare against; to explore options or request the missing states, use `pro-ui-design`). If `PYTHONIOENCODING=utf-8 python3 ~/.projectops/bin/projectops_cli.py ui-design decision` has a decision for this screen, read what was chosen and why before comparing.

The **absolute rules** in `../references/common-rules.md` apply. Arguments: $ARGUMENTS

## What you want to do → command → detailed doc

| Goal | Command | Details |
|---|---|---|
| Output locations (evidence folder · asset candidates) | `figma_cli.py get-output-path --title` | `references/counting.md` |
| Read Figma (screen list → one screen) | `mcp__figma__get_figma_data` | `../references/figma-mcp.md` |
| What does this link point to (file, page, section, screen, element)? What screens are in it? | `figma_cli.py screens --file-key [--node]` | Phase 0 |
| Fetch one screen with the saved token (no MCP needed) · also export the design PNG · a past version | `figma_cli.py fetch --file-key --node --dump-dir [--design-dir --scale --version]` | Phase 0 |
| Save the MCP result file as a dump (do not retype 30KB) | `figma_cli.py ingest --source --file-key --node --dump-dir` | Phase 0 |
| Did the design change since the dump was saved? | `figma_cli.py check-fresh --dump` | Phase 0 · Phase 4 |
| Save a Figma token (once) | `figma_cli.py token --prompt` · `token --from-env NAME` | Phase 0 |
| List elements · effects · styles **without gaps** | `figma_cli.py coverage --dump --node` | `references/counting.md` |
| Did you count every state (disabled · empty value · zero items)? | `coverage` per state node | `../references/design-states.md` |
| Group the assets to download → download | `figma_cli.py assets` → `mcp__figma__download_figma_images` | `references/assets.md` |
| Do downloaded SVGs use features the renderer drops (filter, style, text, gradientTransform)? | `figma_cli.py svg-check --dir` | Phase 2 |
| Translate values to code · decide approximate or omit | — | `references/conversion.md` · `references/framework-gaps.md` |
| Capture the render under the same conditions as the design | `launch_cli.py render run` · `app shot --keep-format` · `web shot --keep-format` | `references/rendering.md` |
| Compare by property (placement · corners · fills · shadows) | `figma_cli.py conform` | `references/comparing.md` |
| Compare by pixels (secondary) · leave out mock-data text and photos · flat areas on one side · text row heights | `figma_cli.py diff [--mask-data text,image --dump --node] [--solids] [--rows]` | Phase 5 |
| Report · pitfall table | — | `references/comparing.md` |
| Store screenshots · feature graphic · icon: specs and per-locale check | `figma_cli.py store-specs` · `store-check --dir` | `references/store-assets.md` |
| Compose per-locale store images (caption + device frame, banner) from app captures | `figma_cli.py store-compose --run-dir` → render with `launch_cli.py web script` → `store-check` | `references/store-assets.md` §Composer |
| Upload store images to the console step by step (never submit for review) | `figma_cli.py store-upload-plan --dir` → `launch_cli.py web upload` → `store-upload-mark` → `store-upload-status` | `references/store-assets.md` §Console upload |
| Per-locale landing pages with hreflang and a sitemap | `figma_cli.py store-pages --run-dir` | `references/store-assets.md` §Landing pages |

## Calling the CLIs

`{PYTHON} {SCRIPTS}/figma_cli.py` stands for the fixed entry point `python3 ~/.projectops/bin/projectops_cli.py figma`, and `{PYTHON} {LAUNCH}/launch_cli.py` for `python3 ~/.projectops/bin/projectops_cli.py launch` (Windows: `python`; keep `PYTHONIOENCODING=utf-8`).
If the entry point is missing or answers `scripts_not_found`, run the fallback block in `../references/script-invocation.md` §Fallback lookup block once with `SKILL=pro-figma` and once with `SKILL=pro-launch`, and use the printed paths as `{SCRIPTS}` and `{LAUNCH}`. `{PROJECT_ROOT}` is the git root.
**pro-launch does the capturing** (`../pro-launch/SKILL.md`).

## Common rules

- **Each command returns one JSON object.** Decide the next move from `ok` · `code` · `summary` · `next`. **You make the judgment.**
  The scripts only count, list and render.
- **One screen at a time.** Passing the whole file without `--node` returns thousands of items you cannot classify. **Shared components before screens.**
- **Look at effects first, and separately.** `effect_counts` → `effects`, one line at a time. The code must have as many as there are indexes `boxShadow[0]` · `[1]` ….
  Do not swap blur (the layer itself blurs) and background blur (what is behind it blurs).
- **Every item gets one of three classes**: implemented · approximated (reason required) · omitted (reason required). Leave the reason for approximations and omissions **in a code comment too**.
- **Do not download assets into the evidence folder (`run_dir`).** Use one of `asset_dir_candidates` (files that must be committed). If there are no candidates, ask.
- **Captures for comparison are original PNGs** (`--keep-format`). The pro-launch default (WebP, 1200 on the long side) blurs the pixels.
- **Do not demand a 100% pixel match, and do not add a CI gate by default.** Do not read percentages or blob counts as defect counts.
- The reference is always **the design export**. A golden made by the implementer is not a reference.
  Get the design export by downloading the screen node with `download_figma_images`, with `pngScale` matched to the device scale (3 for a 3x device). See `references/comparing.md`, "Getting the design export".

## Order: decision rules per phase

**Phase 0: get the locations and read Figma.**

```bash
PYTHONIOENCODING=utf-8 {PYTHON} {SCRIPTS}/figma_cli.py get-output-path --title "{screen name}"
```

Dumps, exports, renders and diff images go under `run_dir` (not tracked). Assets the app uses go in `asset_dir_candidates` (tracked).
Get Figma at `depth: 2` for the screen list → fetch the chosen screen **without `depth`** and keep it **as a file** (cutting with `depth` gives no sign that it was cut).
There is no guarantee that a link's node-id (`238-1846` → `238:1846`) is a screen. If you do not know the node id, ask.

**The design comes first and is the reference.** The developer builds what the designer drew; this skill never edits Figma.


**Start every link with `screens`** when a Figma token is saved (link `node-id=238-1846` → `--node 238:1846`) and follow `link_kind` and `next`; then `fetch` the chosen screen (REST, no MCP needed), or `ingest` the MCP result file without retyping it; `check-fresh` before building and again before comparing (`design_changed` → fetch again and recount). **Never paste, read or print a token yourself, and never ask for one in the chat**; on `figma_token_missing` or `figma_token_rejected` ask the user which `options` to take. **Read `references/design-access.md` before the first of these calls.**


**Phase 1: classify everything.**

```bash
PYTHONIOENCODING=utf-8 {PYTHON} {SCRIPTS}/figma_cli.py coverage --dump {dump file} --node {node id}
```

Classify elements (`elements`: is it on screen) · effects (`effects`: is not a single line missing) · styles (`items`) **without leaving any out**.
`styles_resolved` tells you how many references were resolved. Run it for every state node, and pass states the design **does not have** on as things to request.

**Phase 2: download the assets.** `get_figma_data` does not give images (`IMAGE-SVG` nodes have no shape data).

```bash
PYTHONIOENCODING=utf-8 {PYTHON} {SCRIPTS}/figma_cli.py assets --dump {dump file} --node {node id}
```

Pass the returned `nodes` **as is** to `download_figma_images`'s `nodes`, with `localPath` set to the absolute path of the chosen asset folder.
After downloading, check `rename_me` · `certain: false` · 0-byte files · the count, and run `svg-check --dir {asset folder}`. Items marked `baked_effect` **come in larger**:
remove the effect from the code, keep the downloaded size, and center it on the shape. After placing them, sweep every `fill`/`stroke` value to find colors not in the tokens.

**Phase 3: translate.** The classification table is the worklist. Use existing tokens and components first (`references/conversion.md`).
For spots the framework cannot take as is (inner shadow, glow etc.), see `references/framework-gaps.md`.

**Phase 4: compare by property (before pixels).** Run `check-fresh` first; a changed design makes every finding below meaningless.

```bash
PYTHONIOENCODING=utf-8 {PYTHON} {SCRIPTS}/figma_cli.py conform --dump {dump} --render {app render.png} --node {screen node id}
#   --check corners,fills,shadows   narrow down     --fail-on high   exit code 1 at that level or above (default none)
#   --mask-top 59 --mask-bottom 21  skip the OS-drawn status bar and home indicator     --mask-node {id}  skip a photo placeholder that data fills
```

Findings come out as definite statements, such as `[high] … top-left r=16 → the render is square`.
Placement is checked first: when a box's edges are not on the design's lines, its corners are not judged (a shifted box makes corner probes lie).
Nodes named like a status bar, home indicator or keyboard are skipped automatically (`skipped_system_nodes`).
**When a corner comes out square, do not set the radius again; check whether a child covers it**
(Flutter `clipBehavior: Clip.antiAlias` · CSS/RN `overflow: hidden`). If an `INSTANCE` has only a `componentId` and no style,
fetch the component node separately.

**Phase 5: compare by pixels (secondary).** Render at the same logical size, the same safe area and with the same content as the design (`references/rendering.md`).

```bash
PYTHONIOENCODING=utf-8 {PYTHON} {LAUNCH}/launch_cli.py render snapshot --root {repo}
PYTHONIOENCODING=utf-8 {PYTHON} {LAUNCH}/launch_cli.py render run --root {repo} --cmd "{render command}" --collect "{render output glob}" --cleanup {temp folder}
PYTHONIOENCODING=utf-8 {PYTHON} {LAUNCH}/launch_cli.py app shot --device "$DEV" --keep-format --out render   # or straight from the device (borrow it with device acquire and release it when done)
PYTHONIOENCODING=utf-8 {PYTHON} {LAUNCH}/launch_cli.py web shot --keep-format --out render
PYTHONIOENCODING=utf-8 {PYTHON} {SCRIPTS}/figma_cli.py diff --render {app render.png} --design {design export.png} --out {diff.png} \
  --mask-top {status bar height} --mask-bottom {home indicator height}
```


**Screens that show data:** put the design's own texts and images into the mock data first; leave out only what mock data cannot reproduce (`--mask-data text,image --dump {dump} --node {screen node id}`, `--mask-node {id}` for a gray placeholder). A low percentage is not a pass: open every blob. Details, `--solids`, `--rows`, `shift_probe`, `--bg`: `references/pixel-compare.md`.

**Phase 6: check components separately at 3x.** Shadows, glows and 1px borders vanish on a full screen at 1x. The pro-launch browser
is fixed at 1x, so for 3x run temporary render code with `render run` (`references/rendering.md`).

**Phase 7: report.** **Omissions and approximations go at the top**, then property comparison, and pixel comparison last. Write values so they can be recounted (coordinates · size · mean difference),
and record the node id you compared against. Format and pitfall table: `references/comparing.md`.


## Failures

On a `code` you do not know, or `ok: false`: `references/failure-codes.md` has the next action per code (token, dump, ingest, render, store-* codes).

## Shared references

| Document | Read when |
|---|---|
| `references/design-access.md` | Phase 0: link kinds, `fetch`, `ingest`, `check-fresh`, saving a token |
| `references/pixel-compare.md` | Phase 5: `diff` masks, data screens, blobs |
| `references/failure-codes.md` | Any `ok: false` or unknown `code` |
| `../references/common-rules.md` | Always, at start: absolute rules, confirmation gates, issue state, push |
| `../references/agent-conduct.md` | When a tool is missing or you are about to say it cannot be done |
| `../references/sensitive-info.md` | Right before saving an artifact or posting to GitHub: masking table, self-review |

## Customize

Your own language, tone and rules apply: see `../references/preferences.md`. Read them once at the start: run the snippet in `../references/preferences.md` with `SKILL_ID=pro-figma`.
Keys for this skill: the common `language`, `tone`, `rules` only.
Preferences change presentation only; approval gates, secret protection and `--dry-run` stay in force.
