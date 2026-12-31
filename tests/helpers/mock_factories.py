"""Shared lightweight mock/stub factories used across unit, UI, and integration tests."""

import json
import threading
from pathlib import Path
from typing import Iterable
from unittest.mock import MagicMock

from pyegclamui.core.config import Config
from pyegclamui.core.updater import ClamUpdater


def make_isolated_config(tmp_path: Path) -> Config:
    """Creates a fresh Config instance backed by a temporary directory."""
    cfg = Config.__new__(Config)
    cfg.config_file = tmp_path / "config.json"
    cfg._lock = threading.RLock()
    cfg._defer_save = False
    cfg._dirty = False
    cfg.data = {}
    cfg.load()
    return cfg


def make_mock_socket() -> MagicMock:
    """Creates a context-manager-capable mock socket object."""
    sock = MagicMock()
    sock.__enter__.return_value = sock
    return sock


def make_mock_proc(lines: Iterable[str], returncode: int = 0) -> MagicMock:
    """Creates a fake subprocess.Popen yielding stdout lines with a fixed returncode."""
    proc = MagicMock()
    proc.stdout.readline.side_effect = list(lines)
    proc.returncode = returncode
    proc.poll.return_value = returncode
    return proc


def make_mock_clam_updater(
    update_result: tuple[bool, str] = (True, "Signatures up to date"),
    engine_version: str = "1.5.5",
) -> MagicMock:
    """Creates a mocked ClamUpdater suitable for GlobalUpdatePipeline tests."""
    mock_updater = MagicMock(spec=ClamUpdater)
    mock_updater.detector = MagicMock()
    mock_updater.detector.get_engine_version.return_value = {"clamav_version": engine_version}
    mock_updater.run_update.return_value = update_result
    return mock_updater


def write_json(path: Path, data: dict) -> Path:
    """Helper to persist test JSON manifests cleanly."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    return path
