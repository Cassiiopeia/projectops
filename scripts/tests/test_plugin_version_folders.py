"""An update in progress leaves <version>.tmp~<hash> folders in the plugin cache: they are not installed versions."""
from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]


def _load(relative_path: str):
    spec = importlib.util.spec_from_file_location(Path(relative_path).stem, ROOT / relative_path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("relative_path", ["scripts/projectops_cli.py", "skills/pro-launch/scripts/launch_resolver.py"])
def test_temporary_update_folder_is_not_a_version(relative_path):
    resolver = _load(relative_path)
    assert resolver.parse_version("4.167.3") == (4, 167, 3)
    assert resolver.parse_version("4.167.3.tmp~741b6e92") is None
