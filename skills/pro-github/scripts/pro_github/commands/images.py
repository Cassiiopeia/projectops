"""Evidence image subcommands: upload release assets (returns markdown), delete."""
from __future__ import annotations

import argparse
import http.client
import re
import tempfile
from pathlib import Path

from common import projectops_paths
from common.emit import emit
from common.gh_client import EVIDENCE_TAG, GitHubAPIError, ReleaseAssetLimitError
from common.video import (
    DEFAULT_MAX_VIDEO_HEIGHT_PIXELS, DEFAULT_MAX_VIDEO_SECONDS, GIF_MAX_SECONDS, VideoError, find_ffmpeg_tools, is_video_file, prepare_video,
)
from pro_github.registry import Command
from pro_github.responses import api_error, missing_pat


def _release_tag(value: str) -> str:
    """Reject values unusable as a tag (whitespace, control chars, ~^:?*[\\ etc.) at the argument stage (#701).

    Put into a URL as is, they leak an InvalidURL exception as handler_error, so report bad_args like other subcommands.
    """
    if not value or re.search(r"[\s\x00-\x1f\x7f~^:?*\[\\]", value) or value.startswith(("-", "/")):
        raise argparse.ArgumentTypeError(
            f"invalid tag: {value!r} (no spaces, control characters or ~^:?*[)")
    return value


def _positive_int(value: str) -> int:
    try:
        number = int(value)
    except ValueError:
        number = 0
    if number < 1:
        raise argparse.ArgumentTypeError(f"expected a whole number of 1 or more, got {value!r}")
    return number


def cmd_upload_image(args, api) -> int:
    """Upload images and videos to the evidence release and return the markdown ready to paste.

    GitHub's official attachment upload needs a browser session, so a PAT cannot use it. Release assets
    are the only PAT-capable path, and they were measured to render as <img> in both issue bodies and comments
    (details in the gh_client comments). A video goes up as mp4 + a clickable GIF preview, because a release-asset mp4 is only a link.
    """
    pat = api.get_github_pat(args.owner, args.repo)
    if not pat:
        return missing_pat()
    # Check files first. Hitting the network first turns "file missing" into "repo missing" (404)
    # and hides the cause. If there is nothing to upload, there is no reason to call the API.
    missing = [f for f in args.files if not Path(f).expanduser().is_file()]
    if len(missing) == len(args.files):
        return emit({
            "ok": False, "code": "no_image_uploaded",
            "error": "no files to upload",
            "failed": [{"file": f, "error": "file not found"} for f in missing],
        })

    # Videos need ffmpeg: refuse before any upload so nothing is half done
    if any(is_video_file(f) for f in args.files):
        try:
            find_ffmpeg_tools()
        except VideoError as error:
            return emit({"ok": False, "code": error.code, "error": str(error), "next": error.next_step, "uploaded": 0})

    try:
        # If private, anonymous access is blocked and images break. Warn before uploading —
        # finding out after means the broken image is already in the issue.
        warning = None
        if api.is_repo_private(args.owner, args.repo, pat):
            warning = ("images do not render in a private repo (anonymous access is blocked). "
                       "The URL is issued, but the image shows as broken in issues.")

        images, videos, failed = [], [], []
        # Markdown of each uploaded file, in the order the files were given
        markdown_parts: list[str] = []
        # Reuse the tag rolled over by the limit for the next file (so each file does not start again from a full release)
        current_tag = args.tag
        limit_error = None
        for position, f in enumerate(args.files):
            try:
                if is_video_file(f):
                    video = _upload_video(args, api, f, pat, current_tag)
                    videos.append(video)
                    markdown_parts.append(video["markdown"])
                    current_tag = video["tag"]
                    continue
                image = api.upload_evidence_image(args.owner, args.repo, f, pat, tag=current_tag, prefix=args.prefix)
            except FileNotFoundError as e:
                failed.append({"file": f, "error": str(e)})
                continue
            except VideoError as e:
                failed.append({"file": f, "error": e.code, "detail": str(e), "next": e.next_step})
                continue
            except ReleaseAssetLimitError as e:
                # Report what was already uploaded, and mark the remaining files as failed
                limit_error = e
                failed.extend({"file": rest, "error": "release_asset_limit"} for rest in args.files[position:])
                break
            except (http.client.HTTPException, OSError) as e:
                # Dropped connection or cut response: the server may already hold this file
                failed.append({"file": f, "error": "network_error", "detail": f"{type(e).__name__}: {e}"})
                continue
            except GitHubAPIError as e:
                # Nothing uploaded yet: the plain API error says more. Otherwise keep the finished URLs
                if not images and not videos:
                    raise
                failed.append({"file": f, "error": "api_error", "detail": str(e)})
                continue
            # Local path — ui-design rewrite-images matches by path instead of file name
            images.append({**image, "file": str(Path(f).expanduser().resolve())})
            markdown_parts.append(image["markdown"])
            current_tag = image.get("tag", current_tag)

        if not images and not videos and limit_error is not None:
            return _asset_limit_response(args, limit_error)
        if not images and not videos:
            return emit({"ok": False, "code": "no_image_uploaded",
                         "error": "no images were uploaded", "failed": failed})

        uploaded = images + videos
        out = {
            "count": len(uploaded),
            "images": images,
            "videos": videos or None,
            # Joined so it can be pasted into a body or comment file as is
            "markdown": "\n".join(markdown_parts),
            "tag": current_tag,
            "failed": failed or None,
            "private_warning": warning,
            "summary": (" and ".join(part for part in (f"{len(images)} image(s)" if images else "",
                                                       f"{len(videos)} video(s) (mp4 + GIF preview)" if videos else "") if part)
                        + f" uploaded (release {current_tag})"),
            "next": f"add-comment {args.owner} {args.repo} <issue_number> <body_file>",
        }
        # With one file, put it at the top level so nobody guesses images.0.url
        if len(uploaded) == 1:
            out["url"] = uploaded[0]["url"]
        if failed:
            out["summary"] += f"; {len(failed)} failed: " + ", ".join(Path(item["file"]).name for item in failed)
            out["next"] = ("use the URLs above, then upload only the files in `failed` again. A network_error file may already "
                           f"be on the release: check with api GET {args.owner} {args.repo} releases/tags/{current_tag}")
        return emit(out)
    except GitHubAPIError as e:
        return api_error(e)


def _upload_video(args, api, path: str, pat: str, tag: str) -> dict:
    """One video > mp4 and GIF preview uploaded (mp4 first) > {name, url, asset_id, preview, markdown, notes, tag, ...}"""
    source = Path(path).expanduser()
    if not source.is_file():
        raise FileNotFoundError(f"file not found: {source}")
    scratch_parent = projectops_paths.temp_dir("github")
    scratch_parent.mkdir(parents=True, exist_ok=True)
    # Re-encoded files and the GIF live only until the upload is done (the source is never changed)
    with tempfile.TemporaryDirectory(dir=scratch_parent) as work_folder:
        prepared = prepare_video(source, Path(work_folder), args.max_seconds, args.max_height)
        mp4 = api.upload_evidence_image(args.owner, args.repo, str(prepared.mp4_path), pat, tag=tag, prefix=args.prefix)
        preview = api.upload_evidence_image(args.owner, args.repo, str(prepared.gif_path), pat, tag=mp4["tag"], prefix=args.prefix)
    size_megabytes = mp4["size"] / (1024 * 1024)
    link_text = f"{source.stem}.mp4 ({prepared.uploaded_seconds:.0f}s, {size_megabytes:.1f} MB)"
    notes = []
    if prepared.was_trimmed:
        notes.append(f"cut to the first {args.max_seconds}s of {prepared.duration_seconds:.0f}s")
    if prepared.was_reencoded:
        notes.append(f"re-encoded to mp4 (h264, up to {args.max_height}p)")
    if prepared.uploaded_seconds > GIF_MAX_SECONDS:
        notes.append(f"the GIF preview shows the first {GIF_MAX_SECONDS}s, the mp4 has all of it")
    return {
        "file": str(source.resolve()), "name": mp4["name"], "url": mp4["url"], "asset_id": mp4["asset_id"], "size": mp4["size"],
        "duration_seconds": round(prepared.uploaded_seconds, 1), "tag": preview["tag"],
        "preview": {"name": preview["name"], "url": preview["url"], "asset_id": preview["asset_id"], "size": preview["size"],
                    "seconds": round(prepared.preview_seconds, 1), "fps": prepared.preview_fps, "longest_side": prepared.preview_longest_side},
        # The GIF plays in the issue and links to the mp4; the second line is the plain link
        "markdown": f"[![{source.stem} preview]({preview['url']})]({mp4['url']})\n[{link_text}]({mp4['url']})",
        "notes": notes or None,
    }


def _asset_limit_response(args, error) -> int:
    """Every evidence release to roll over into is full: tried tags and next action"""
    return emit({"ok": False, "code": "release_asset_limit", "error": str(error), "tried_tags": error.tried_tags,
                 "next": (f"delete old evidence with delete-image {args.owner} {args.repo} <asset_id>, or upload again with "
                          f"upload-image {args.owner} {args.repo} <file> --tag <new tag>")})


def cmd_delete_image(args, api) -> int:
    """Delete uploaded evidence. Used to clean up what was uploaded for verification."""
    pat = api.get_github_pat(args.owner, args.repo)
    if not pat:
        return missing_pat()
    try:
        api.delete_release_asset(args.owner, args.repo, args.asset_id, pat)
        return emit({"asset_id": args.asset_id, "status": "deleted",
                     "summary": f"deleted evidence asset {args.asset_id}"})
    except GitHubAPIError as e:
        return api_error(e)


# ── Arguments ──

def _configure_upload_image(parser) -> None:
    parser.add_argument("owner")
    parser.add_argument("repo")
    parser.add_argument("files", nargs="+", help="image or video file paths, one or more (video: mp4, mov, webm, m4v; needs ffmpeg)")
    parser.add_argument("--tag", type=_release_tag, default=EVIDENCE_TAG, help=f"evidence release tag (default {EVIDENCE_TAG})")
    parser.add_argument("--prefix", default=None, help="prefix for the asset name (e.g. issue585)")
    parser.add_argument("--max-seconds", type=_positive_int, default=DEFAULT_MAX_VIDEO_SECONDS,
                        help=f"video: longest clip kept, longer ones are cut (default {DEFAULT_MAX_VIDEO_SECONDS})")
    parser.add_argument("--max-height", type=_positive_int, default=DEFAULT_MAX_VIDEO_HEIGHT_PIXELS,
                        help=f"video: tallest picture in pixels, taller ones are shrunk (default {DEFAULT_MAX_VIDEO_HEIGHT_PIXELS})")


def _configure_delete_image(parser) -> None:
    parser.add_argument("owner")
    parser.add_argument("repo")
    parser.add_argument("asset_id", type=int, help="evidence asset ID (integer)")


COMMANDS = [
    Command(name="upload-image", help="upload images and videos (mp4 + GIF preview) to the evidence release and get markdown", run=cmd_upload_image,
            configure=_configure_upload_image),
    Command(name="delete-image", help="delete an uploaded evidence image", run=cmd_delete_image,
            configure=_configure_delete_image),
]
