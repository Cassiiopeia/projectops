"""Video evidence for upload-image: probe, shrink to an uploadable mp4, make a short GIF preview (needs ffmpeg and ffprobe)

GitHub shows a release-asset mp4 only as a link, so a video goes up as mp4 + GIF preview (the GIF is clickable and points to the mp4).
Limits: MAX_VIDEO_BYTES, a length and a height (shrunk when over), GIF_MAX_SECONDS and GIF_MAX_BYTES for the preview.
"""
from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

VIDEO_EXTENSIONS = frozenset({".mp4", ".mov", ".webm", ".m4v"})

# Uploaded mp4: largest file, longest clip and tallest picture before it is re-encoded
MAX_VIDEO_BYTES = 25 * 1024 * 1024
DEFAULT_MAX_VIDEO_SECONDS = 60
DEFAULT_MAX_VIDEO_HEIGHT_PIXELS = 720

# GIF preview: only the first seconds (a longer GIF is heavy; the mp4 holds the whole clip) and a size cap (GitHub proxies images over about 5 MB poorly)
GIF_MAX_SECONDS = 12
GIF_MAX_BYTES = 5 * 1024 * 1024
# (frames per second, longest side in pixels), tried in order until the file fits GIF_MAX_BYTES
GIF_ATTEMPTS = ((10, 560), (8, 480), (6, 400), (5, 320))

# One ffmpeg run (encoding a minute of 720p takes seconds; this only stops a hung process)
FFMPEG_TIMEOUT_SECONDS = 300
FFMPEG_INSTALL_HINT = "install ffmpeg (brew install ffmpeg / apt install ffmpeg / winget install ffmpeg), then run upload-image again"
# Codecs every browser and phone plays; anything else is re-encoded
_PLAYABLE_VIDEO_CODEC = "h264"


class VideoError(Exception):
    """A video cannot be prepared: code is the response code, next tells what to do"""

    def __init__(self, code: str, message: str, next_step: str | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.next_step = next_step


@dataclass(frozen=True)
class PreparedVideo:
    """mp4 and GIF preview ready to upload, with what was changed (re-encoded, cut) so the answer can say it"""

    mp4_path: Path
    gif_path: Path
    duration_seconds: float
    uploaded_seconds: float
    preview_seconds: float
    was_reencoded: bool
    was_trimmed: bool
    preview_fps: int
    preview_longest_side: int


def is_video_file(path: str | Path) -> bool:
    return Path(path).suffix.lower() in VIDEO_EXTENSIONS


def find_ffmpeg_tools() -> tuple[str, str]:
    """(ffmpeg, ffprobe) paths; VideoError ffmpeg_missing when either is absent"""
    ffmpeg, ffprobe = shutil.which("ffmpeg"), shutil.which("ffprobe")
    if not (ffmpeg and ffprobe):
        missing = [name for name, found in (("ffmpeg", ffmpeg), ("ffprobe", ffprobe)) if not found]
        raise VideoError("ffmpeg_missing", f"{' and '.join(missing)} not found on PATH: needed to upload a video (mp4 + GIF preview)",
                         FFMPEG_INSTALL_HINT)
    return ffmpeg, ffprobe


def probe_video(ffprobe: str, path: Path) -> dict:
    """ffprobe > {duration_seconds, width, height, codec}; VideoError unreadable_video when it is not a playable video"""
    command = [ffprobe, "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=codec_name,width,height:format=duration",
               "-of", "json", str(path)]
    try:
        completed = subprocess.run(command, capture_output=True, encoding="utf-8", errors="replace", timeout=FFMPEG_TIMEOUT_SECONDS)
        info = json.loads(completed.stdout or "{}")
        stream = info["streams"][0]
        return {"duration_seconds": float(info["format"]["duration"]), "width": int(stream["width"]), "height": int(stream["height"]),
                "codec": stream.get("codec_name", "")}
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError) as error:
        raise VideoError("unreadable_video", f"cannot read {path.name} as a video ({type(error).__name__})",
                         "record again, or convert it to mp4 first") from error


def _run_ffmpeg(ffmpeg: str, arguments: list[str], output: Path) -> None:
    """One ffmpeg run that must leave a non-empty output file"""
    try:
        completed = subprocess.run([ffmpeg, "-y", "-loglevel", "error", *arguments, str(output)], capture_output=True,
                                   encoding="utf-8", errors="replace", timeout=FFMPEG_TIMEOUT_SECONDS)
    except (OSError, subprocess.SubprocessError) as error:
        raise VideoError("ffmpeg_failed", f"ffmpeg did not run ({type(error).__name__})") from error
    if completed.returncode != 0 or not output.is_file() or output.stat().st_size == 0:
        raise VideoError("ffmpeg_failed", f"ffmpeg failed for {output.name}: {(completed.stderr or '').strip()[-300:] or 'no output file'}")


def _reencode_mp4(ffmpeg: str, source: Path, output: Path, max_seconds: int, max_height: int) -> None:
    """Any video > mp4 (h264, even size, fast start), cut to max_seconds and shrunk to max_height when taller"""
    _run_ffmpeg(ffmpeg, ["-i", str(source), "-t", str(max_seconds), "-vf", f"scale=-2:'min({max_height},ih)'",
                         "-c:v", "libx264", "-preset", "veryfast", "-crf", "28", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "64k",
                         "-movflags", "+faststart"], output)


def _make_gif_preview(ffmpeg: str, mp4: Path, output: Path) -> tuple[int, int]:
    """First GIF_MAX_SECONDS of the mp4 > GIF within GIF_MAX_BYTES > (fps, longest side) used"""
    for fps, longest_side in GIF_ATTEMPTS:
        fit = f"scale='if(gt(iw,ih),min(iw,{longest_side}),-2)':'if(gt(iw,ih),-2,min(ih,{longest_side}))':flags=lanczos"
        filters = f"fps={fps},{fit},split[first][second];[first]palettegen=max_colors=96[palette];[second][palette]paletteuse=dither=bayer:bayer_scale=4"
        _run_ffmpeg(ffmpeg, ["-t", str(GIF_MAX_SECONDS), "-i", str(mp4), "-filter_complex", filters, "-loop", "0"], output)
        if output.stat().st_size <= GIF_MAX_BYTES:
            return fps, longest_side
    raise VideoError("gif_preview_too_large", f"the GIF preview is still over {GIF_MAX_BYTES // (1024 * 1024)} MB at {GIF_ATTEMPTS[-1][1]} px",
                     "cut the clip to the part that matters (ffmpeg -ss <start> -t <seconds>) and upload again")


def prepare_video(source: Path, work_folder: Path, max_seconds: int = DEFAULT_MAX_VIDEO_SECONDS,
                  max_height: int = DEFAULT_MAX_VIDEO_HEIGHT_PIXELS) -> PreparedVideo:
    """Video file > mp4 + GIF preview in work_folder. The source is used as is when it is already a small h264 mp4 (checked: type, codec, size,
    length, height); otherwise it is re-encoded and cut. VideoError when ffmpeg is missing, the file is no video or a result stays too big
    """
    ffmpeg, ffprobe = find_ffmpeg_tools()
    info = probe_video(ffprobe, source)
    is_playable_as_is = (source.suffix.lower() in (".mp4", ".m4v") and info["codec"] == _PLAYABLE_VIDEO_CODEC
                         and source.stat().st_size <= MAX_VIDEO_BYTES and info["duration_seconds"] <= max_seconds
                         and info["height"] <= max_height)
    mp4 = source
    if not is_playable_as_is:
        mp4 = work_folder / f"{source.stem}.mp4"
        _reencode_mp4(ffmpeg, source, mp4, max_seconds, max_height)
        if mp4.stat().st_size > MAX_VIDEO_BYTES:
            raise VideoError("video_too_large", f"{source.name} is still {mp4.stat().st_size // (1024 * 1024)} MB after shrinking "
                             f"(limit {MAX_VIDEO_BYTES // (1024 * 1024)} MB)",
                             "upload again with a smaller --max-seconds or --max-height, or cut the clip to the part that matters")
    gif = work_folder / f"{source.stem}-preview.gif"
    fps, longest_side = _make_gif_preview(ffmpeg, mp4, gif)
    uploaded_seconds = probe_video(ffprobe, mp4)["duration_seconds"]
    return PreparedVideo(
        mp4_path=mp4, gif_path=gif, duration_seconds=info["duration_seconds"], uploaded_seconds=uploaded_seconds,
        preview_seconds=min(GIF_MAX_SECONDS, uploaded_seconds), was_reencoded=not is_playable_as_is,
        was_trimmed=info["duration_seconds"] > max_seconds, preview_fps=fps, preview_longest_side=longest_side)
