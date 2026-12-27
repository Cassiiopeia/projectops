#!/usr/bin/env python3
"""Regenerate shared copies (extras plugin, standalone core skill CLIs) from their originals. Never edit the copies directly.

--check: write nothing, list the copies that differ from their originals and exit 1.
"""
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXTRAS = ROOT / "plugins" / "projectops-extras"
# (original, path inside extras) — what extras skills point to via ../references + the hook runner
COPIES = [
    ("skills/references/config-rules.md", "skills/references/config-rules.md"),
    ("skills/references/preferences.md", "skills/references/preferences.md"),
    ("skills/references/untrusted-text.md", "skills/references/untrusted-text.md"),
    ("skills/references/sensitive-info.md", "skills/references/sensitive-info.md"),   # pro-brain self-review before saving a note
    ("skills/references/script-invocation.md", "skills/references/script-invocation.md"),   # fixed entry point + extras fallback block
    ("hooks/run_python.sh", "hooks/run_python.sh"),
    ("hooks/run_python.ps1", "hooks/run_python.ps1"),
    ("scripts/common/redact.py", "skills/pro-skill-bug/scripts/bug/redact.py"),   # redaction rules original (extras cannot use common)
    ("scripts/common/proc.py", "skills/pro-remote-link/scripts/tunnel/proc.py"),  # original of the per-OS process liveness check
    ("scripts/common/proc.py", "skills/pro-brain/scripts/brain/proc.py"),  # PGLite owner-lock liveness (a signal-0 probe kills on Windows)
    ("scripts/common/credentials.py", "skills/pro-brain/scripts/brain/credentials.py"),  # credential store accessor (team brain token)
    ("scripts/common/credentials.py", "skills/pro-gbrain/scripts/gbrain_ops/credentials.py"),  # provisioner admin key by credential name
    # projectops home layout (config / work / log / OS temp): every extras package that touches the home
    ("scripts/common/reclaim.py", "skills/pro-orchestra/scripts/orchestra/reclaim.py"),
    ("scripts/common/code_consult_record.py", "skills/pro-orchestra/scripts/orchestra/code_consult_record.py"),   # the record merge-pr also asks for
    ("scripts/common/shell_words.py", "skills/pro-orchestra/scripts/orchestra/shell_words.py"),   # pasteable command words on every shell
    ("scripts/common/device_lock_bridge.py", "skills/pro-orchestra/scripts/orchestra/device_lock_bridge.py"),   # device lock name rule + pro-launch lease reader
    ("scripts/common/proc.py", "skills/pro-orchestra/scripts/orchestra/proc.py"),   # OS-safe pid liveness for the pro-launch lease check
    ("scripts/common/projectops_paths.py", "hooks/projectops_paths.py"),
    ("scripts/common/projectops_paths.py", "skills/pro-skill-bug/scripts/bug/projectops_paths.py"),
    ("scripts/common/projectops_paths.py", "skills/pro-remote-link/scripts/tunnel/projectops_paths.py"),
    ("scripts/common/projectops_paths.py", "skills/pro-disk-cleanup/scripts/disk/projectops_paths.py"),
    ("scripts/common/projectops_paths.py", "skills/pro-brain/scripts/brain/projectops_paths.py"),
    ("scripts/common/projectops_paths.py", "skills/pro-gbrain/scripts/gbrain_ops/projectops_paths.py"),
    ("scripts/common/projectops_paths.py", "skills/pro-usage-guard/scripts/usage_guard/projectops_paths.py"),
    ("scripts/common/projectops_paths.py", "skills/pro-orchestra/scripts/orchestra/projectops_paths.py"),
    # first-use offer: whether to show a recommended setup and remembering it
    ("scripts/common/first_use.py", "skills/pro-usage-guard/scripts/usage_guard/first_use.py"),
    ("scripts/common/first_use.py", "skills/pro-orchestra/scripts/orchestra/first_use.py"),
    # JSON argument parser and bad_args answer: every standalone extras CLI
    ("scripts/common/json_arguments.py", "skills/pro-skill-bug/scripts/bug/json_arguments.py"),
    ("scripts/common/json_arguments.py", "skills/pro-brain/scripts/brain/json_arguments.py"),
    ("scripts/common/json_arguments.py", "skills/pro-gbrain/scripts/gbrain_ops/json_arguments.py"),
    ("scripts/common/json_arguments.py", "skills/pro-usage-guard/scripts/usage_guard/json_arguments.py"),
    ("scripts/common/json_arguments.py", "skills/pro-orchestra/scripts/orchestra/json_arguments.py"),
    ("scripts/common/json_arguments.py", "skills/pro-disk-cleanup/scripts/disk/json_arguments.py"),
    ("scripts/common/json_arguments.py", "skills/pro-remote-link/scripts/tunnel/json_arguments.py"),
    # Claude Code profile discovery: original lives in pro-brain, pro-gbrain wires the same profiles
    ("plugins/projectops-extras/skills/pro-brain/scripts/brain/claude_profiles.py",
     "skills/pro-gbrain/scripts/gbrain_ops/claude_profiles.py"),
]

# (original, path from the repo root): core skills whose CLI runs without scripts/common
CORE_COPIES = [
    ("scripts/common/projectops_paths.py", "skills/pro-image/scripts/pro_image/projectops_paths.py"),
    ("scripts/common/json_arguments.py", "skills/pro-code-consult/scripts/arch/json_arguments.py"),
    ("scripts/common/projectops_paths.py", "skills/pro-code-consult/scripts/arch/projectops_paths.py"),   # config.json for personal comment rules
    ("scripts/common/json_arguments.py", "skills/pro-image/scripts/pro_image/json_arguments.py"),
    # Quick tunnel (consent, download, open, check): pro-remote-link owns it, pro-ui-design uses the same code
    *((f"plugins/projectops-extras/skills/pro-remote-link/scripts/tunnel/{name}.py", f"skills/pro-ui-design/scripts/pro_ui_design/tunnel/{name}.py")
      for name in ("__init__", "cloudflared", "opening", "probe", "processes", "state")),
    ("scripts/common/proc.py", "skills/pro-ui-design/scripts/pro_ui_design/tunnel/proc.py"),
    ("scripts/common/projectops_paths.py", "skills/pro-ui-design/scripts/pro_ui_design/tunnel/projectops_paths.py"),
    # Store review policy rules: the original is a workflow script (installed into app repos), the skill CLI reuses the same pure rules
    (".github/scripts/store_review.py", "skills/pro-changelog-deploy/scripts/store_review.py"),
    # Release-notes markers and writing: the skill writes the PR body with the same code the workflow reads it with
    (".github/scripts/release_notes.py", "skills/pro-changelog-deploy/scripts/release_notes.py"),
]

def copy_pairs():
    """Every (original, copy) pair, both relative to the repo root."""
    return [(src, str(EXTRAS.relative_to(ROOT) / dst)) for src, dst in COPIES] + CORE_COPIES


def stale_copies():
    """Copies that are missing or differ from their original (bytes)."""
    return [dst for src, dst in copy_pairs()
            if not (ROOT / dst).is_file() or (ROOT / dst).read_bytes() != (ROOT / src).read_bytes()]


if __name__ == "__main__":
    if "--check" in sys.argv[1:]:
        stale = stale_copies()
        for dst in stale:
            print(f"out of date: {dst}")
        if stale:
            sys.exit("run: python3 scripts/sync_extras.py")
        sys.exit(0)
    for src, dst in copy_pairs():
        target = ROOT / dst
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / src, target)
        shutil.copymode(ROOT / src, target)
        print(f"synced {dst}")
