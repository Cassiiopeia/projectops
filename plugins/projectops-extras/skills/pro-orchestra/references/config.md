# Orchestra settings

Every value has a default in code, so nothing is required. `effective` prints each setting with the layer it came from
(`effective --run <run>` shows the settings of that run's project from any folder).

## Layers

Later layers override earlier ones.

| # | Layer | Where | Holds |
|---|---|---|---|
| 1 | `default` | code | the defaults below |
| 2 | `user` | `config.json` > `orchestra` (every key except `projects`) | runtimes in use, tier > model map, personal defaults |
| 3 | `project` | `version.yml` > `metadata.template.options.orchestra`, shared in git | lead policy, optional reserve, kind overrides, forbidden commands, optional worker cap. **Never profile aliases** |
| 4 | `personal` | `config.json` > `orchestra.projects.<project>` | this machine's choices for one project |

Accounts and aliases are never copied here: profiles come from `pro-usage-guard`, and `effective` warns when `version.yml`
holds one. Read it with `prefs config --section orchestra` and write with `prefs put orchestra.<key>` (`../../references/config-rules.md` §3 and §4), never with a file tool; keep the rest.
`setup` writes layer 2 (`--apply --yes`) and, once and only while the block is missing, layer 3 (`--project --yes`);
it copies `config.json` to a private backup beside it before rewriting the `orchestra` section and keeps the newest 5
of its own backups (`config.json.bak-pro-orchestra-*`).

`version.yml` takes nested blocks, scalars and lists, not inline `{ }` maps:

```yaml
metadata:
  template:
    options:
      orchestra:
        lead:
          succession: same-model
          allow: [claude:opus]
          when_exhausted: wait
        kinds:
          implement: mid
          review: top
        forbid: ["device release --all"]
```

## Settings

| Key | Default | Meaning |
|---|---|---|
| `spend` | `normal` | How fast quota is spent; own layers only. `generous`: review backlog 6. `saving`: 2 workers, backlog 2, ceiling `sonnet`, handoff 90 large and 85 small. Values set by hand win. When the user says to go all out or to save, run `setup --answer spend=generous` or `spend=saving` |
| `machine.heavy_slots` | `1` | How many may hold the heavy lock (builds, tests, video analysis) at once; the next one waits in line |
| `machine.max_load_per_core`, `machine.min_free_disk_gb` | `2.0`, `5` | While another worker runs, a new one waits and the answer says why; `0` = off |
| `machine.min_free_disk_gb_to_wake` | `10` | The watcher wakes no limit-stopped worker under this free space (the lead is told once), and at most one per 2 minutes; `0` = off |
| `handoff_at` | none (by plan) | Pass the lead on at this percent of the lead's `five_hour` window, or on a usage-guard `stop` |
| `handoff_at_by_plan` | `large: 95`, `small: 90` | Used while `handoff_at` is unset. Large: Claude Max, Team, Enterprise; Codex Pro, Team, Enterprise. An unreadable plan counts as small and is said |
| `handoff_at_by_profile` | `{}` | Profile alias: its own percent, ahead of the two above |
| `handoff_minutes_left` | `15` | From 80 percent on, also hand over when the window would be full within this many minutes at the current speed; `0` = off |
| `lead.succession` | `same-model` | Who may become lead (multi mode): `same-model`, `same-provider`, `allow-list` |
| `lead.allow` | `[]` | `provider:model` entries, most preferred first: the allow-list policy and the downgrade order |
| `lead.wait_guard` | `on` | Refuse the seated lead foreground waiting and long commands (`orchestra wait` instead); `off` disables |
| `lead.watch` | `on` | The usage-limit watcher of a run (`SKILL.md` "When the usage limit comes"); `off` never starts it |
| `lead.on_limit` | `wait` | What the watcher does for a lead or worker at its limit: `tell` only says so; `wait` wakes it after the reset; `successor` starts a new session on an allowed account |
| `lead.transcript_for` | `[]` | Profile aliases a successor on which may read the old lead's transcript for missing notes (the conversation goes to that account) |
| `lead.foreground_seconds` | `20` | Longest `sleep` or tool timeout the lead may use in the foreground |
| `lead.when_exhausted` | `wait` | No successor has room: `wait` for the earliest reset or `downgrade` to the next model in `allow` |
| `reserve.lead` | `null` | Percent of the lead's profile and the next successor kept away from workers; off by default |
| `refresh_after.turns` · `.bytes` | `300` · `2000000` | Lead steps or transcript bytes after which the lead hands over to a fresh session on its own profile |
| `max_workers` | `null` | Optional hard cap; by default parallelism is limited by overlap, usage, memory and the review backlog |
| `review_backlog` | `3` | Reported, unreviewed tasks that pause new dispatch |
| `review.light_max_lines` | `150` | Changed lines up to which the lead reviews a green diff itself |
| `loop_guard.max_messages_without_status_change` | `4` | Messages per task and pair, with no status change, before the lead is told (nothing is stopped) |
| `retry.other_model_after_failures` · `retry.stop_after_failures` | `2` · `3` | Failures before advising another model, and before stopping the task |
| `expiring_first_minutes` | `60` | Spend a window that resets within this many minutes before it is lost |
| `expiring_min_room_percent` | `10` | ... but only while it still has this many points of room |
| `lease_minutes` | `15` | A claim, and the agent's registered lease, hold this long without a `heartbeat` |
| `reap.orphans` | `adopt` | Live agents under a gone parent: `adopt` (hang them under the lead) or `stop` |
| `allow_worker_sessions` | `false` | Let workers open separate agent sessions (the hook denies it otherwise) |
| `workers.accounts_allowed` | unset | Profile aliases workers may run on (user layers only) |
| `forbid` | `[]` | Commands no worker may run, listed in every brief (for example `device release --all`) |
| `runtimes.preferred` | unset | Runtime dispatch picks first when it fits (`claude-code`, `paseo`, `orca`); unset: the runtime the lead runs in, then registry order. A task that needs its own session still goes to one that can open it |
| `workers.mode` | `auto` | How a worker that needs its own session starts: `auto` (idle open tab, else new session), `open-tabs`, `spawn`, `subagent` (in-process only). Setup asks once when two ways or more exist |
| `workers.effort` | unset | Thinking effort id every new worker starts with (`low`, `medium`, ...); unset leaves it to the runtime. A machine's own effort wins. Orca passes it only together with a mapped model |
| `platforms` | `[]` | Systems every group (`add --on`) has to cover: `macos`, `windows`, `linux`. Belongs in `version.yml` |
| `machines.<name>` | none | Other computers that may take work, written by `machine add`: `os`, `runtime`, `ref`, `worker` (`agent`, `model`, `effort`, `mode`), `start`, `repos`, `can`. Only read from the user layer, so a repository can never name one. Holds no link, token or password |
| `runtimes.paseo.models` | `{}` | Optional override, short name > model id (`{"<short name>": "<model id>"}`); empty passes the short name and you resolve the id with Paseo |
| `workers.permissions` | `bypass` | `bypass`: workers never stop at a permission prompt (see SKILL.md "Worker permissions"); `runtime-default`: each runtime's own default. `version.yml` can only set `runtime-default` |
| `runtimes.paseo.mode` | unset | One exact Paseo session mode id for workers (for example `acceptEdits`); wins over `workers.permissions` |
| `runtimes.orca.agents` | `{}` | Provider > Orca agent id when it is not the provider's own (`{"claude": "omp"}`); built in: claude, codex, antigravity, omp, pi |
| `runtimes.orca.models` | `{}` | Short name > Orca model id (`orca agent models`); unmapped full id: passed as it is; unmapped short name: no `--model`, the agent's own default |
| `unlimited_profiles` | `[]` | Agents on a model with no subscription quota (below). Only read from your own layers, never from `version.yml` |
| `machine.min_free_mb.<kind>` | `implement` 800, `verify` 1500, others 0 | Free memory this machine needs before a worker of that kind starts |

Flows (`flows`, `flow`, `flow_commands`): `flows.md`.

## Kinds and tiers

The kind you give a task, not the agent, chooses the model tier. Both maps can be overridden.

| Kind | Tier (`kinds`) | Note |
|---|---|---|
| `design` | top | feature design, decisions |
| `ui-design` | top | mockups, CSS design (`pro-ui-design`) |
| `review` | top | independent read, another model or provider than the implementer when one is allowed |
| `implement` | mid | follows a written plan task |
| `investigate` | mid | read-only, returns findings |
| `verify` | mid | runs the app, web or server (`pro-launch`, `pro-agent-test`) |
| `ops` | low | issue, report, commit, merge, deploy |

| Tier (`tiers`) | Default model |
|---|---|
| `top` | `claude:opus` |
| `mid` | `claude:sonnet` |
| `low` | `claude:sonnet` |

A user without Claude maps `top` to a model of another provider (`<provider>:<model>`). Usage rules, per-model rules and
profile aliases stay in `pro-usage-guard`; orchestra reads them and never stores them.

## Unlimited profiles (`orchestra.unlimited_profiles`)

A self-hosted or company model run by omp or pi costs no subscription quota, so usage-guard has nothing to read for it.
List such models as unlimited profiles:

```json
"unlimited_profiles": [{"alias": "omp-redhorse", "agent": "omp", "model": "custom-provider/redhorse", "tiers": ["low"]}]
```

- `alias`: the name `route`, `dispatch --profile`, the ledger and `workers.accounts_allowed` use (never the `<provider>:.<folder>`
  form of a usage-guard alias). `agent`: the runtime's agent id (`omp`, `pi`). `model`: the agent's own model id, passed to
  it unchanged (`--model`). `tiers`: the tiers it may serve, `["low"]` when left out.
- `max_sessions` / `max_sessions_per_lead` (optional, 1 or more): workers that may use this model at once on this computer /
  of one run, for a model served by your own hardware. Left out: no limit. Subscription profiles never have one.
- `route` and `dispatch` take the first entry whose `tiers` hold the kind's tier (lowered to an `assign` ceiling) before any
  quota profile, without asking usage-guard: a failing usage-guard or a stale login does not stop it. An `assign` entry
  with a `use` list, a sub-agent and a `--profile` naming a quota account keep their own way.
- Only Orca starts one (`worker-start --agent <agent> --model <model>`, no `account select`). Under Claude Code or Paseo the
  entry is skipped with its reason; `dispatch --profile <alias>` there answers `runtime_mismatch`.
- A broken entry refuses `route` and `dispatch` with `bad_unlimited_profiles` until it is fixed.
- Seats: `dispatch` reserves one atomically before the call (`model:<model id>` in `lock list` and `status`, with the holders);
  the worker's `claim` takes it over, and report, fail, cancel, reap, run close or a worker the app ended free it. A seat not
  claimed within 5 minutes is given up and `claim` takes a new one or is refused. Full: the automatic choice goes on to the
  next profile (`skipped` says why), `--profile` answers `model_seats_full`; `lock wait model:<id>` queues for one, and the
  next `dispatch` of that run uses it. Seats are keyed by the model id, so two aliases of one model share them.
- A task sent with `--machine` is counted on the computer that serves the model, by its own config and `lock list`. `dispatch`
  asks there first when the worker's agent is not a subscription tool or a capped profile here declares the model: it answers
  `machine_seat_lookup` with a helper call (never the capped model), then takes `--seat-file <its reply>`. No clear reply
  (offline, older projectops) is `machine_seat_unknown` and nothing starts. `report`, `fail` and `close-task` name a `seat_call`
  that gives the seat back; a forgotten one frees itself after 12 hours (`machine seat give --holder <run>:<task>` sooner).
  Sessions started outside orchestra are not counted: also set the server's own limit (llama-server `--parallel`, vLLM
  `--max-num-seqs`).
- `setup` lists omp (`~/.omp*/agent/`) and pi (`~/.pi/agent/`) folders and the custom models of their `models.yml` or
  `models.json` (provider names and model ids only), and asks which of them cost no quota.

## Setup answers

`setup` asks only what detection cannot answer, one question at a time with a recommended answer. Each answer id is the
setting it sets; pass them back as `--answer id=value`: `runtimes.preferred`, `lead.succession`, `lead.allow`,
`tiers.top`, `tiers.mid`, `tiers.low`, `workers.mode`, `workers.permissions`, `workers.effort`, and every runtime setting an adapter declares, such as
`runtimes.paseo.mode` (accepted but not asked; `unset` leaves it alone). `unlimited_profiles` is asked only when omp or pi
holds custom models: `agent:model` entries, comma separated, `@low+mid` after a model for more tiers, `#N` or `#total/per-lead` for the seat limits (recommend `#1` for a
model that runs on this computer), or `none`; the answer replaces the whole list.

## Work style (`orchestra.style`)

The owner's way of working as data: rules with examples, gates and lead settings. The fitting part is copied into every
worker brief; without a style the brief is unchanged. Write it with commands, not by hand:

| Command | Does |
|---|---|
| `style import --file F [--yes]` | JSON (`{"style": {...}}`) or a markdown list; previews, `--yes` writes |
| `style add --id I --text T [--good G --bad B] [--kinds K] [--projects owner/repo] [--roles lead,worker]` | one rule; a same id needs `--replace`, a similar rule needs `--yes` |
| `style list [--kind K] [--role R]` · `style remove --id I` · `style gate ACTION LEVEL` | what is in force, delete, set a gate |

- **Gates**: `auto`, `tell` (message the lead first), `ask` (the user's yes), `never`. Among the user's own layers the
  stricter value wins; an action nobody set is `ask`. `effective` shows each gate with the layer that set it.
- **Gates are text in the brief. Nothing in code stops a worker from doing a gated action.**
- **`version.yml` can only tighten**: it may raise a gate and add rules with new ids (a mapping keyed by id, because lists
  of mappings cannot be stored there). Its rules stand under "From the repository", after the user's. An attempt to loosen
  is ignored and named in `warnings`.
- A rule's `text` is English (it goes into every brief, and other languages cost several times the tokens);
  `text_user` keeps the user's own words for `style list` (`--text-user`). Briefs get the rules as a Markdown list.
- A rule is at most 300 characters per field. Tokens, e-mail addresses and phone numbers are refused.
- `review.max_rounds` (3): how often a task comes back with points. `minutes.<kind>`: running minutes before the lead is
  asked, none by default; `add --minutes` wins. Only time between heartbeats counts, so a pause or usage limit does not.
- A `design_first` entry that is a task kind is enforced: a plain `report` is refused until `approve`.
- `style.workers` holds `report_max_lines` and `design_first`. Parallel workers, effort and models are the settings above
  (`max_workers`, `workers.effort`, `tiers`); `style import` moves `max_parallel`, `effort` and `models.default` (into the
  `mid` and `low` tiers) there.
- `workers.accounts_allowed` (usage-guard aliases, user layers only): workers in their own session run on these profiles
  only, and open tabs are not used while it is set.

## Who does which work (`orchestra.assign`, `orchestra.model_tiers`)

An ordered list: `match` (`kinds`, `roles`: `worker`, `subagent`, `lead`), `use` (best first: `profile` or `provider`, `model`,
optional `effort`), `max_tier`, `when_none` (`next` default, `wait`, `ask`), `not_the_implementer`, `hint` (into that brief only),
`persona` (kept, not used yet). Without it nothing changes.

- `use`, `hint` and `when_none` come from the most specific matching entry (kind and role, then kind, then role).
  `max_tier` is the lowest of **all** matching entries.
- Profiles are usage-guard aliases; an unknown alias refuses the dispatch with the known ones. `workers.accounts_allowed`
  stays the hard limit; `assign` orders inside it.
- Claude models are ranked by family (`haiku` low, `sonnet` mid, `opus` top), whatever the version. Rank others in
  `model_tiers`; under a ceiling a model of unknown tier is refused.
- `version.yml` may only lower a ceiling (`assign` as a mapping keyed by id with `match` and `max_tier`).
- `wait` only answers with the earliest reset: nothing is scheduled. While an entry matches, open tabs are not used
  (their account cannot be seen).
- `assign test --kind K [--role R]` shows who would get the work now and why each entry was skipped.
- **The ceiling holds at `dispatch`. A sub-agent the lead opens by hand is not checked yet.**
