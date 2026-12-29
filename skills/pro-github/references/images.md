# Image and video attachments (issue body · comments · PR body)

> When to read: when putting screenshots, recordings or evidence images into an issue, comment or PR.

Commands have the form `PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/github_cli.py" ...` (SKILL.md "Find the scripts").

Attach screens and recordings to test results that used to be text only. GitHub's official attachment upload **needs a browser session, so it cannot be used with a PAT.** Instead, upload the images as assets to an evidence-only release (`qa-evidence`) and put those URLs in the markdown. Measured in practice: they render as `<img>` in both issue bodies and comments.

```bash
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/github_cli.py" upload-image {owner} {repo} {files...} --prefix issue585
# --tag {tag} : evidence release tag (default qa-evidence)
```

One release holds up to 1000 assets. When it is full, uploads continue automatically to the next release, `qa-evidence-2`, `-3` and so on (created if missing). The tag actually used is in `tag` and `images[].tag` of the response. When all 20 are full you get `code: release_asset_limit` and a `next` (delete old evidence or use a new `--tag`).

**Paste the `markdown` field of the output JSON into the body file as is.** You can upload several images at once.

```json
{"count": 2, "markdown": "![step1](https://...)\n![step2](https://...)", "tag": "qa-evidence",
 "images": [{"name": "...", "url": "...", "asset_id": 123, "renderable": true, "tag": "qa-evidence"}],
 "private_warning": null}
```

If you upload only one image, its address is also in the top-level `url` (`--field url`).

**Order**: get the URLs with `upload-image` → put that markdown into the body `.md` file → post with `create-issue` / `add-comment` / `update-pr`. If you reverse the order, the body goes up without images first.

| Know this | Details |
|---|---|
| **Private repos** | Anonymous access is blocked, so images **do not render.** `private_warning` tells you in advance |
| Formats that render | `.png` `.jpg` `.gif` `.webp` `.svg`; a video goes up as mp4 + GIF preview (below) |
| File names | Non-ASCII characters and spaces break in URLs, so names are converted to alphanumerics automatically and a timestamp makes them unique |
| Undo | `delete-image {owner} {repo} {asset_id}`, for cleaning up uploads made for verification |

```bash
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/github_cli.py" delete-image {owner} {repo} {asset_id}
```

## Video (mp4, mov, webm, m4v)

```bash
PYTHONIOENCODING=utf-8 "{PYTHON}" "{SCRIPTS}/github_cli.py" upload-image {owner} {repo} demo.mp4 --prefix issue585 [--max-seconds 60] [--max-height 720]
```

GitHub plays a video only from its own browser upload, which a PAT cannot use, so a release-asset mp4 stays a link. The command therefore uploads two assets and builds the markdown:

```markdown
[![demo preview](https://.../demo-preview.gif)](https://.../demo.mp4)
[demo.mp4 (24s, 3.1 MB)](https://.../demo.mp4)
```

The GIF plays in the comment; a click on it or on the second line goes to the mp4 (the browser downloads it rather than playing it inline, since a release asset is served as an attachment). Needs `ffmpeg` and `ffprobe`: without them the command stops before any upload with `code: ffmpeg_missing`.

| Limit | Value |
|---|---|
| mp4 length, height, size | 60 s (`--max-seconds`), 720 px (`--max-height`), 25 MB; a clip over any of them, or not h264 mp4, is re-encoded and cut. Still over 25 MB: `video_too_large` |
| GIF preview | first 12 s, at most 5 MB (frame rate and size step down until it fits); the mp4 holds the whole clip |
| Connection dropped or response cut on one file | `network_error` in `failed`; finished URLs are returned. Upload only the failed files again |
| Not a video | `unreadable_video` in `failed` |

The answer has `videos[]` (`url`, `asset_id`, `duration_seconds`, `notes` that say what was cut or re-encoded, `preview.url`, `preview.asset_id`); delete both assets with `delete-image`. With one file the top-level `url` is the mp4. Look at the frames before uploading (`evidence-attach.md`): `mask` does not work on video.

> Do not commit images to the repo. They stay in git history forever and make the repo heavy.
