"""pro-pm memory: only verified or confirmed rules apply, duplicates merge, secrets and chat text are refused, the person can fix and delete."""
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "skills" / "pro-pm" / "scripts"))

from pro_pm import memory_store as store  # noqa: E402


@pytest.fixture(autouse=True)
def _own_home(monkeypatch, tmp_path):
    monkeypatch.setenv("PROJECTOPS_HOME", str(tmp_path))


def test_a_new_rule_waits_for_confirmation_then_applies():
    added = store.add_item("evidence", "o/r", "this owner accepts a CI run link alone for docs changes", now="2026-12-15")
    assert store.exposed_for(["o/r"], now="2026-12-15") == []
    store.change_item(added["item"]["id"], "confirm")
    exposed = store.exposed_for(["o/r"], now="2026-12-16")
    assert [e["id"] for e in exposed] == [added["item"]["id"]]


def test_the_same_rule_written_twice_merges_and_counts_seen_twice():
    first = store.add_item("priority", "o/r", "release blockers before new features", now="2026-12-15")
    second = store.add_item("priority", "o/r", "release blockers before new features", now="2026-12-16")
    assert second["merged_into"] == first["item"]["id"] and len(store.load_items()) == 1
    assert store.is_applied(store.load_items()[0])


def test_secrets_chat_text_and_long_text_are_refused():
    for bad in ("token ghp_abcdefghijklmnopqrstuvwxyz0123456789 is the key", "line one\nline two", "x" * 500, "  "):
        with pytest.raises(store.MemoryError):
            store.add_item("correction", "o/r", bad)
    assert store.load_items() == []


def test_exposure_is_capped_per_day_and_per_answer():
    for rule in ("docs fixes merge without asking", "labels may be repaired alone", "digest goes out each evening",
                 "branch cleanup waits for approval", "releases always ask first"):
        store.add_item("autonomy", "o/r", rule, is_confirmed=True, now="2026-12-15")
    assert len(store.exposed_for(["o/r"], now="2026-12-16")) == store.EXPOSED_ITEM_LIMIT
    assert store.exposed_for(["o/r"], now="2026-12-16") == []


def test_correct_and_delete_work_by_id():
    item = store.add_item("correction", "*", "not this, that", now="2026-12-15")["item"]
    assert store.change_item(item["id"], "correct", "not X, Y")["how"] == "not X, Y"
    assert store.change_item(item["id"], "delete") is None and store.load_items() == []
    with pytest.raises(store.MemoryError):
        store.change_item(item["id"], "delete")
