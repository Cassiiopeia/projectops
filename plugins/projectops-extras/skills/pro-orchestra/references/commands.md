# All commands

Read when you need a command or flag not named in SKILL.md.

Every command is `PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/orchestra_cli.py" <command> ... --lang ko`.
The table lists the main commands and flags; run `<command> --help` for all flags (`--run`, `--lease-minutes`, ...).

| You want | Command |
|---|---|
| Who would get a kind of work now (`orchestra.assign`: account, model, ceiling) | `assign test --kind K [--role R]` |
| Store how the user wants work done; rules and gates go into briefs | `style add\|list\|remove\|gate\|import` |
| Detect runtimes and profiles, ask only what is open, write settings | `setup [--answer id=value ...] [--apply --yes] [--project --yes]` |
| Every setting with the layer it came from | `effective [--run R]` |
| Start a run and become its lead | `init --goal G --session "${CODEX_SESSION_ID:-${PI_SESSION_ID:-$CLAUDE_CODE_SESSION_ID}}" [--agent-id A] [--runtime R] [--profile P] [--transcript F] [--repo PATH]` (`--repo`: the git repository the run works in when you run from another folder; `repo_not_git` otherwise) |
| Lead, task counts, open tasks as id · status · holder · last activity (works from any session); `--all` adds closed tasks, titles, roles and a table. Held tasks show `repo` and `files`, and `overlaps` names tasks of different workers that share files. Each open task has `time_min` (worked · waiting for a device or build slot · for the lead · for the owner), and the summary names what most is waited for now. Answers are one-line compact JSON in English (`--lang ko` for Korean) | `status [--run R] [--all]` |
| Accounts this run may use (the user decides; a saved machine name works too) | `accounts [--set a,b \| --clear]` |
| Add a task | `add --title T --kind K [--scope PATH ...] [--depends-on tN ...]` |
| Inline or worker, which profile and model, may dispatch start | `route --kind K --estimate small\|large [--long] [--needs-other-account]` |
| Connect another computer, or continue its setup | `machine add <name> [--os O] [--ref R \| --new] [--link-from clipboard\|stdin --yes] [--agent A --model M --effort E --start S]` |
| Which machines can take work now | `machine list` / `machine check <name>` / `machine remove <name>` |
| Ask a worker on another machine to stop | `machine stop tN` |
| Hold something that exists once on this computer | `lock take NAME [--minutes N] [--holder-observed gone\|idle]` / `lock wait NAME` (returns once it is yours, in order) / `lock release NAME` / `lock list` (every run's locks and `queues`, `--run` ignored); `lock run NAME -- COMMAND` (under the lock, renewed, released; its exit code); `model:<id>` names the seats of a capped self-hosted model (config.md); `take` / `wait`: judge by the JSON `ok`, exit 3 when refused |
| Task priority (lock queue and dispatch follow it; equal stays first come) · pass a held lock on at once (lead only) | `add --priority urgent\|high\|normal\|low` · `priority <task> <level>` · `lock take-over NAME --agent-id A` · `lock wait\|take\|run --expected-minutes N` (the lead is told when the holder runs over; a `device:` lock counts 20 when not stated) |
| Let idle workers of one run take the next ready task, and keep tasks back from that | `watch --auto-next on\|off [--auto-next-below PERCENT]` · `watch --rest\|--wake AGENT` · `watch --rest AGENT --until HH:MM` (no closed, ended or stalled alert before then) · `add --hold --lock NAME` · `hold <task> [--release]` |
| What the watcher found wrong on this computer, its re-check and issue | `anomaly list` / `anomaly note SYMPTOM [--checked TEXT] [--issue URL]` |
| Stop waiting for a lock (the waiting agent, or the lead of its run with `--agent-id`); the holder keeps it and a running `lock wait` ends | `lock leave NAME` |
| Between two runs: the next in line goes, you keep a place | `lock yield NAME`, then `lock wait NAME` (a wait that timed out keeps its place too) |
| A task on another machine, or one check on several | `add ... --machine <name> [--repo DIR] [--branch B]` / `add ... --on mac,here\|all --check NAME=COMMAND ... [--commit REV] [--order-file F]` |
| A task that works in another repository (a portfolio run's project): its brief carries that repository's rules | `add ... --repo DIR` |
| Results of one check side by side | `compare g1` |
| Start a worker: brief, runtime call, route reason | `dispatch tN [--runtime R] [--role ROLE] [--long] [--needs-other-account] [--profile ALIAS [--model NAME]]` (`--profile` names the account: brief and call are written for it, refused outside the allowed accounts or when usage-guard says stop; an unlimited profile's alias works too, on its own model and tiers; `--model` needs `--profile`) |
| Start several workers: one call each; refused and never-claimed tasks are listed | `dispatch t1 t2 t3` (`status` also names tasks dispatched 5 min ago that nobody claimed) |
| Give a task to an existing session (claimed for it; make the returned send call) | `dispatch tN --session <agent id>` |
| Accept a worker's current task and give it the next order; returns the one send call (the same command again gives it again). Left without `--seen`, the task is accepted and marked without evidence; send work back with `return`, not this | `next <task or agent> --verdict F --order F [--seen "one line"] [--kind K] [--scope P ...]` |
| What a change touches, before you read it: files by risk class, tests touched, lines a move does not explain, a missing `code-consult` or evidence line. Facts only | `review-diff <PR number \| URL \| base..head> [--move-only] [--repo DIR]` |
| Worker takes a task | `claim tN --role ROLE --agent-id A --session S [--runtime R] [--profile P] [--model M]` |
| Renew a lease | `heartbeat tN --agent-id A` |
| Hand in a result | `report tN --agent-id A --summary-file F [--path P ...]` |
| Record the final reply of a worker on another machine or in a group | `report tN --reply-file F` |
| Accept a reported task (lead) | `verify tN --seen "one line" [--allow-identical "why"] [--second-reader AGENT_ID]`; it warns when the diff touches saving, deleting, exporting or migrating data with no second reader, and offers `remove-worktree` for a clean, pushed worktree whose issues are closed; a task added with `add --issue <URL\|number>` needs its proof on that issue first (a UI issue with no picture, GIF or video only adds a `visual_evidence_recommended` warning) |
| Send a report or design back, approve a design (lead) | `return tN --points-file F` / `approve tN` |
| Hand in a design, or a report after `return` (worker) | `report tN --design-file F` / `report tN --summary-file F --answers-file F` |
| Time limit of a task; more time, or cut it (lead) | `add ... --minutes M` / `extend tN --minutes M` / `split tN --tasks-file F` |
| Record a failed attempt and get the retry advice | `fail tN --agent-id A --reason-file F` |
| Message to another session (returns the call that sends it) | `send --from ROLE --to ROLE --kind order\|report\|question\|answer\|handoff --task tN --text-file F` |
| Question for the user, their answer, open ones | `decide add --question-file F [--task tN]` / `decide answer dN --text-file F` / `decide list [--all]` |
| Which agent holds a role, or owns a session | `whois --role lead` / `whois --session S` |
| Record a sub-agent, session or job under its parent | `agent register --parent P --id I --kind subagent\|session\|job [--role ROLE] [--runtime-ref R] [--worktree W] [--session S]` |
| Expired leases: status calls to make, then act on the answers | `reap` / `reap --observed-file F` |
| Run a long command without waiting for it | `wait --for "<command>" [--task tN] [--kill-after M] [--here]` / `wait --list` / `wait --status J` |
| Be woken once when one worker reports, fails or ends | `wait --worker tN [--here]` |
| Is it time to pass the lead on, refresh, or save and wait | `lead check [--turns N] [--transcript F] [--profile P] [--model M]` |
| A run file is damaged (`store_unreadable`) | `restore` shows what the copy lacks; `restore --yes` only on the user's word |
| Stop a worker and everything below it, or the run | `stop <task>` / `stop --agent <id>` / `stop --all`, then `stop --verify`; `resume` with the same target, then `send` the next order. Report `still_running` and `unknown` as they are |
| Become the lead (first command of a successor) | `lead take [--agent-id A] [--session S] [--profile P] [--force]` |
| End a handover pause when `lead check` cannot | `lead resume` |
| Every open run on this computer, and the way back | `find` |
| List what closed runs no longer need (nothing is removed) | `gc [--closed-issue N ...]` |
| Remove that list, only after the user read it and said yes; never add `--yes` on your own | `gc --apply --yes --list F` |
| Keep a run for good | `keep <run> [--remove]` |
| The usage-limit watcher of the run | `watch` / `watch --off` / `watch --on` / `watch --once` |
| Keep what only the lead knows | `lead note --kind decided\|promised\|watch\|waiting --text-file F` |
| Keep what the user asked for, then close it | `lead note --kind waiting --text '<their words>' [--task tN] [--issue URL]` · `lead note done <id> --proof <text>`; open ones show in `status`, and `close` lists them |
| Messages to the lead not handled yet | `lead inbox`, then `lead inbox ack <id>...` |
| Write `handoff.md` for a successor now | `handoff` |
| Pass the lead to another account in one step (lead only) | `handover --dry-run` first, then `handover [--to ALIAS] [--wait-min 5]`: starts the successor with your model and returns once it holds the seat on that account, else you stay lead |
| Move the task of a worker stopped at its limit | `handover --task tN [--to ALIAS] [--dry-run]`: no waiting for the lease; refused while the worker or a build of its runs |
| Figures of a run, or two runs side by side | `metrics [--run R] [--compare R2] [--transcript F]` |
| End the run: closed time, pointer cleared, figures, next steps | `close [--force] [--transcript F]` |
