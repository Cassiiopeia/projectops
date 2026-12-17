# Failure code → next action

Read when a command returns `ok: false` or a `code` you do not know.

| code | Next action |
|---|---|
| `dump_not_found` · `dump_unreadable` | Save the dump to a file again (JSON or YAML). Do not paste the MCP response in directly |
| `source_not_found` · `source_unreadable` | Check the path of the file the harness saved the `get_figma_data` result to |
| `unknown_wrapper` | `ingest` does not recognise the file shape and will not guess. Tell the user; do not retype the dump |
| `meta_not_found` | The dump was not saved with `ingest`. Run `ingest` on the result file first |
| `figma_token_missing` · `figma_token_rejected` | Ask the user which `options` to take (see Phase 0). Do not read or print the token |
| `figma_file_not_found` | The file key is wrong, or the token's account cannot open the file |
| `export_failed` | `fetch` saved the dump but not the design PNG. Retry, or export the node another way |
| `no_tty` · `env_empty` | `token --prompt` needs the user's own terminal; or the named environment variable is empty |
| `node_not_found` | `--node` is not in the dump. Pick the screen node again from the `depth: 2` list, or fetch that node |
| `no_style_found` | Zero style items. Check that the node id is right and that the dump includes styles (fetched without `depth`). Passing with zero items means no comparison was done |
| `render_not_found` · `image_not_found` · `image_unreadable` | Check the render and design PNG paths. If they were shrunk to WebP, capture again with `--keep-format` |
| `imaging_missing` | The image library (Pillow) is missing. Suggest installing it to the user |
| `unknown_check` | `--check` accepts only `corners` · `fills` · `shadows` |
| `dir_not_found` (svg-check) | Pass the folder the assets were downloaded to |
| `bad_mask_data` · `dump_required` | `--mask-data` takes `text`, `image` or both, and needs `--dump` and `--node` |
| `bad_bg` · `bad_mask` | `--bg` must be `auto` or `RRGGBB` · `--mask-top`+`--mask-bottom` must be 0 or more and less than the design height |
| `conformance_failed` | There are items at or above `--fail-on`. Fix the listed items, or record a reason for approximating or omitting them |
| `dir_not_found` | `store-check --dir` does not exist. Export the images into `{store}/{locale}/{slot}/` first (`references/store-assets.md`) |
| `run_dir_invalid` · `scenes_not_found` · `scenes_unreadable` · `scenes_invalid` | `store-compose`: `--run-dir` must be the `run_dir` from `get-output-path`; write `scenes.json` at `<run_dir>/store/` (`references/store-assets.md` §Composer) |
| `not_ready` · `dir_outside_output_root` · `checklist_unreadable` · `item_not_found` | `store-upload-*`: pass `store-check` first; keep images inside the output root; use the checklist path and keys from `store-upload-plan` |
| `pages_not_found` · `pages_unreadable` · `pages_invalid` | `store-pages`: write `pages.json` at `<run_dir>/store/` (`references/store-assets.md` §Landing pages) |
| `mkdir_failed` | Could not create the output location. Check permissions and `--root` |
| `bad_args` | Check the subcommand and required arguments (`--dump` · `--render` · `--design` · `--title`) |
