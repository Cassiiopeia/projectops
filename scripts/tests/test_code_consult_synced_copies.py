"""code-consult scan must count a file copied by a sync script once, not once per copy (#1490)."""
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills" / "pro-code-consult" / "scripts"))

from arch.origins import SourceInventory  # noqa: E402

SHARED_SOURCE = "\n".join(f"VALUE_{index} = {index}" for index in range(8)) + "\n"


def _write(root: Path, relative: str, text: str):
    target = root / relative
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def _owned_paths(root: Path) -> list:
    return sorted(relative for relative, _language, _text, _origin in SourceInventory(root).owned())


def test_identical_copies_are_skipped_when_a_sync_script_exists():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        _write(root, "common/shared.py", SHARED_SOURCE)
        _write(root, "skills/one/shared.py", SHARED_SOURCE)
        _write(root, "skills/two/shared.py", SHARED_SOURCE)
        _write(root, "tools/sync_shared.py", "print('copies common/shared.py into the skills')\n")
        inventory = SourceInventory(root)
        assert [path for path, *_ in inventory.owned() if path.split("/")[-1] == "shared.py"] == ["common/shared.py"]
        assert inventory.excluded["generated"]["count"] == 2


def test_identical_copies_stay_counted_without_a_sync_script():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        _write(root, "common/shared.py", SHARED_SOURCE)
        _write(root, "skills/one/shared.py", SHARED_SOURCE)
        assert _owned_paths(root) == ["common/shared.py", "skills/one/shared.py"]


def test_a_copy_that_was_edited_stays_counted():
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        _write(root, "common/shared.py", SHARED_SOURCE)
        _write(root, "skills/one/shared.py", SHARED_SOURCE + "EXTRA = 1\n")
        _write(root, "tools/sync_shared.py", "print('sync')\n")
        assert "skills/one/shared.py" in _owned_paths(root)
