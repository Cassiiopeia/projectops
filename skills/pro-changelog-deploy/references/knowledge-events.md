# Knowledge capture events

When `knowledge.capture_events` exists, use `/pro-gbrain` after each issue report (`event report --issue N`) and after
confirmed deployment success (`event deploy --issue N --outcome success`). Follow `needs_note` by updating the same
issue record and delivering it with `--note FILE --apply --yes`. An automerge is not evidence of deployment success.
Disabled events are skipped; do not also run the legacy capture path for these events. Record delivery failures as
follow-up work without changing the deployment outcome. Existing CI ingestion is inspected before adding any runner.
`/pro-gbrain` is a projectops-extras skill, not a `projectops_cli.py` skill: load it and run its
`{SCRIPTS}/gbrain_cli.py event ...` (its SKILL.md finds `{SCRIPTS}`).
