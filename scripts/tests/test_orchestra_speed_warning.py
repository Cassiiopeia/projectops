"""The usage warning must fire on speed, not only on percent (#1550): a window that empties within minutes"""
import sys
import time
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "plugins/projectops-extras/skills/pro-orchestra/scripts"


def test_a_window_emptying_in_minutes_warns_the_lead(tmp_path, monkeypatch):
    monkeypatch.setenv("PROJECTOPS_HOME", str(tmp_path / "home"))
    monkeypatch.syspath_prepend(str(SCRIPTS))
    from orchestra import config, limit_signals, project, roster, store, usage, watcher

    # Recorded history: 20% ten minutes ago, 75% now (5.5% a minute, far below the 80% line)
    def usage_at(percent):
        window = usage.WindowUsage(name="5h", used_percent=percent, resets_in_minutes=200, scope=None)
        return usage.ProfileUsage(provider="claude", profile_alias="claude:.claude-b", status=usage.STATUS_OK, is_estimated=False,
                                  windows=(window,))

    monkeypatch.setattr(usage, "status", lambda: [usage_at(20)])
    limit_signals.reading(is_forced=True)
    saved = store.read_json(limit_signals.reading_path(), {})
    saved["at"] = time.time() - 600
    store.write_json(limit_signals.reading_path(), saved)
    monkeypatch.setattr(usage, "status", lambda: [usage_at(75)])
    read = limit_signals.reading(is_forced=True)

    run = tmp_path / "run"
    run.mkdir()
    lead = roster.set_role(run, "lead", "lead-agent", "paseo", "claude:.claude-b", None)
    told = []
    monkeypatch.setattr(watcher, "_say_once", lambda run_, key, text, **options: told.append(text) or [text])
    watcher._near_limit(run, lead, read, config.load(project.detect(tmp_path)))
    assert told and told[0].startswith("usage warning:") and "full in about 5 min" in told[0], told
