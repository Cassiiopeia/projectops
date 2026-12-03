"""Tools that show up on this machine (folder or Orca hook) but have no usage source here: listed, fetch = unsupported
To support one, write providers/<id>.py with the same contract and drop its row here.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .. import snapshot as shape
from . import base

ORCA_HOOKS_FOLDER = (".orca", "agent-hooks")

# id, label, signs it is installed (paths under home), Orca hook name, reason code (i18n "unsupported_reasons")
UNSUPPORTED_TOOLS = (
    ("gemini", "Gemini CLI", (".gemini/oauth_creds.json", ".gemini/google_accounts.json"), "gemini", "no_source"),
    ("droid", "Factory Droid", (".factory",), "droid", "no_source"),
    ("openclaude", "OpenClaude", (".openclaude",), "openclaude", "no_source"),
    ("devin", "Devin", (".devin",), "devin", "no_source"),
    ("command-code", "Command Code", (".commandcode",), "command-code", "no_source"),
    ("opencode-go", "OpenCode Go", (".local/share/opencode/auth.json",), None, "not_ported"),
    ("muse", "Muse Code", (".config/muse",), None, "not_ported"),
)


@dataclass(frozen=True)
class UnsupportedProvider:
    ID: str
    LABEL: str
    markers: tuple
    hook_name: str | None
    reason: str

    def discover(self) -> list[shape.ProfileRef]:
        home = base.home()
        found = next((home / marker for marker in self.markers if (home / marker).exists()), None)
        hook = home.joinpath(*ORCA_HOOKS_FOLDER, f"{self.hook_name}-hook.sh") if self.hook_name else None
        if found is None and not (hook and hook.is_file()):
            return []
        path = found if found is not None else hook
        return [base.single_profile(self.ID, path, "default", note="orca-hook" if found is None else None)]

    def profile_for_path(self, path, source: str = "auto", note: str | None = None) -> shape.ProfileRef:
        return base.single_profile(self.ID, path, Path(path).expanduser().name, source=source, note=note)

    def locate_credential(self, ref: shape.ProfileRef) -> shape.CredentialRef:
        return shape.CredentialRef("none")

    def fetch(self, ref: shape.ProfileRef, alias: str) -> shape.UsageSnapshot:
        return shape.failed(ref, alias, shape.STATUS_UNSUPPORTED, f"unsupported_{self.reason}", tool=self.LABEL)


PROVIDERS = tuple(UnsupportedProvider(*row) for row in UNSUPPORTED_TOOLS)
