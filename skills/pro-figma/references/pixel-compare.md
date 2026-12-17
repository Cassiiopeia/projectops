# Phase 5 details: comparing by pixels

Read at Phase 5, before the first `diff`, and when the screen shows data (lists, names, photos).

**Screens that show data** (lists, names, photos): the design holds sample values.
First put **the design's own texts and images into the mock data**, so everything can be compared exactly.
Only what mock data cannot reproduce (photos from the API, real text lengths) is left out with
`--mask-data text,image --dump {dump} --node {screen node id}`. A designer's gray photo placeholder is a plain fill, so name it: `--mask-node {id}` (repeatable, `diff` and `conform`). Everything else (layout, colors, shapes, spacing) must still match.
The response lists every box left out (`data_excluded`). Check text styles by value with `coverage`, and check long data separately (wrapping, ellipsis).
Static screens (terms, onboarding) get no mask.
A low percentage is not a pass: open every blob, and add `--solids` (flat color areas on one side only) and `--rows` (text rows paired by height).
Also check the other direction (on screen but not in the design) and layers the dump lists but the export does not show (`references/comparing.md`).

If there are several blobs, **start with `shift_probe`**. If `looks_shifted: true`, one container has shifted. Blobs where text sits are usually harmless;
blobs on shapes, spacing or backgrounds are real mistakes. If the design's corners are transparent, pass `--bg RRGGBB`.
