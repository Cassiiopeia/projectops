# Switch bar: options, languages and conditions on one page

> When to read: before writing a mockup that compares options or shows something that appears only sometimes.

The viewer's top bar already switches light/dark and width. A mockup adds its own switches by declaring them once:

```html
<div class="app-screen">
  <header data-show-lang="en">Backup</header><header data-show-lang="ko">&#48177;&#50629;</header>
  <div data-show-option="a" data-show-if="backupOff">banner at the top of the list</div>
  <ul>...the real list...</ul>
  <div data-show-option="b" data-show-if="backupOff">card under the list</div>
</div>
<script>
  UIDesign.declare({
    options: [{ id: "a", label: "A · Banner" }, { id: "b", label: "B · Card" }],
    recommended: "b", reason: "It does not push the list down",
    languages: [{ id: "en", label: "English" }, { id: "ko", label: "Korean" }],
    conditions: [{ id: "backupOff", label: "Backup is off", on: true }, { id: "answered", label: "Already answered" }],
  });
</script>
```

| Attribute | Shown when |
|---|---|
| `data-show-option="a b"` | one of these options is chosen |
| `data-show-if="x y"` | all these conditions are on |
| `data-hide-if="x"` | none of these conditions is on |
| `data-show-lang="ko"` | this language is chosen |

- Options sit inside the real screen, at the position they would have, never side by side on an empty canvas.
- Give every "it appears only when..." rule a condition toggle, so the person sees both states.
- `recommended` names one option and `reason` is one short line.
- For drawing that attributes cannot express: `UIDesign.onChange(({ option, language, conditions }) => ...)`.
- "Pick this one" in the bar records the shown option; `choices` reads it.
- Capture: `capture --option b` or `--all-options` switches the option; `--lang ko`, `--on backupOff,answered` (`--on ""` for all off).
