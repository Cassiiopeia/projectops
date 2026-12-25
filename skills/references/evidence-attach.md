# Evidence: attach it by default, check it first

> When to read: before writing an issue, a completion comment, a report or a QA report.

The reader should see what you saw without asking. **Attach as much useful information as you have, without being told.** Checking for sensitive content is what you never skip.

## What goes where

| Writing | Attach by default |
|---|---|
| New issue | Every image in the conversation that relates to it: the bug screenshot, the reference, the mockup |
| Completion comment or report | Everything the work produced that shows the result (the list below), and what you could not verify |
| QA or defect report | The capture or recording of each finding, plus the log lines around it |

**For a completion comment, collect all that apply, not one of each:**

| Change | Attach |
|---|---|
| Screen, layout, text on screen | Before and after captures of every changed screen (light and dark when both change) |
| Motion, transition, a flow of several screens, speed | A GIF or mp4 of it (`upload-image` takes both: an mp4 goes up with a GIF preview that plays in the comment) |
| Behavior, bug fix | The command or request with its output before and after, the key log lines, the run link |
| Tests | A table: one row per scenario with the actual result, failures and what was not run included |
| Numbers (speed, size, count) | The same measurement before and after, with its unit |

- **Where to find them:** a pasted image's path appears in its message (`[Image: source: <path>]`). Captures are in the paths your tool results returned. That file may be temporary and disappear later, so copy it somewhere lasting early in the work; upload it after the approval the skill asks for. If it has no path anywhere, or the file is gone, write the rest first, then ask for it once.
- **Choose:** every item that adds information, none that repeats another. Final state, not each step. A change with nothing to show gets no filler image; say why in one line.
- **UI issues:** a change that people see (label or title tag `ui`/`design`, a screens/widgets file touched, a "Done when" line asking for a screenshot or GIF) should carry before and after pictures, and a GIF or mp4 when something moves. `finish-issue` and `orchestra verify` add a `visual_evidence_recommended` warning when none is there. It is a goal, not a gate: nothing is refused for it, and `Evidence: none` does not make the warning go away.
- **Video:** record the clip with `pro-launch` (`app record start` then `app record stop`), then `upload-image <clip.mp4>` (no need for its own `--gif`). A clip over 60 s or 720 px tall, or not h264 mp4, is cut and re-encoded; the GIF preview shows the first 12 s. It needs `ffmpeg`.
- **Closing depends on it:** `finish-issue --outcome done` checks the issue comments (not the body) for result evidence (image, video link, run link, log excerpt, result table, or an `Evidence: none — <reason>` line) and warns or, with `evidence.level: block` in `version.yml`, refuses to close. Acceptable evidence per change type: `common-rules.md` §Issue state rules. Run `github_cli.py evidence-gaps {owner} {repo}` to list closed issues that still lack it, and UI issues with no picture, GIF or video (info).

## Check every item before posting

Do this yourself. The commands only help.

1. **Open every image with Read and look at all of it,** including corners: status bars, notifications, browser tabs and profile icons, side panels, file paths.
2. **Read every log excerpt.** `redact` catches known formats only. It cannot know that a name or an internal host is sensitive.
3. **Hide what you find,** then open the masked copy with Read to confirm it is covered and the point of the image survives.

| Look for | |
|---|---|
| Credentials | Tokens, passwords, API keys, cookies, session IDs, signed URLs, QR codes |
| Personal data | Real names, emails, phone numbers, addresses, IDs, payment details, faces, other people's messages |
| Internal details | Server IPs, internal hosts, account IDs, customer data, unrelated private projects |

**Public repos get extra care.** A screenshot of a different private product does not go on a public issue; use a sample or describe it. Test data that only looks real still gets masked.

## Commands

```bash
launch_cli.py mask <image> --rect x,y,width,height [--rect ...]   # solid cover in image pixels, written to a new file
launch_cli.py redact <text file>                                  # known secret and personal formats, written to a new file
launch_cli.py shrink <images...>                                  # smaller files, after masking
github_cli.py upload-image {owner} {repo} <files...> --prefix ... # then paste the returned markdown into the body
```

Originals are never changed. Upload only the masked copies. Blur is not used, because blurred text can sometimes be recovered. `mask` does not handle animated GIFs or video: fix the mockup or test data and record again.

**A video is checked frame by frame before it goes up:** `ffmpeg -i clip.mp4 -vf fps=1/2 /tmp/frames/f%02d.png`, then open every frame with Read.

## Logs

Run `redact`, read the result, and quote only the lines that matter, inside a collapsed block:

```markdown
<details><summary>Failing run: 3 lines around the error</summary>

(lines)

</details>
```

Say which command or run it came from. Link the CI run instead of pasting a long log. A GitHub comment holds about 65,000 characters.

## When to ask

Do not ask "should I include the images?" Ask only when:

- You cannot mask it with confidence, or the sensitive part is the point of the image. Leave out that one item and ask about it. Post the rest.
- The image has no path you can find.

Approval gates that a skill already has still apply to the post itself. In the final message, say how many items you attached and what you masked, by kind and not by value. In a private repo uploaded images do not render for readers, so say so if `private_warning` comes back.
