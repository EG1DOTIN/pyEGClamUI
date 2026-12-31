"""
Integration tests verifying Config batch updates propagate cleanly to ClamScanner CLI args
and shared ClamEngineDetector cache invalidation.
"""

import os
from unittest.mock import patch

import pytest

from pyegclamui.core.detector import ClamEngineDetector
from pyegclamui.core.scanner import ClamScanner
from tests.helpers.mock_factories import make_isolated_config

pytestmark = pytest.mark.integration


def test_batched_settings_propagate_to_clamscan_args(tmp_path, monkeypatch):
    """Ensures Config.batch() flushes once and updates generated clamscan CLI flags."""
    cfg = make_isolated_config(tmp_path)
    scanner = ClamScanner()
    scanner.config = cfg
    monkeypatch.setattr(scanner.detector, "get_clamscan_path", lambda: "/usr/bin/clamscan")

    saves = 0
    orig_replace = os.replace

    def count_replace(s, d):
        nonlocal saves
        saves += 1
        return orig_replace(s, d)

    with patch("pyegclamui.core.config.os.replace", side_effect=count_replace):
        with cfg.batch():
            cfg.set("scan_settings", "max_file_size_mb", 120)
            cfg.set("scan_settings", "extract_archives", False)
            cfg.set("scan_settings", "include_only_extensions", ["exe", "dll"])

    assert saves == 1
    args = scanner.build_clamscan_args([str(tmp_path)])
    assert "--max-filesize=120M" in args
    assert "--scan-archive=no" in args
    assert any("exe" in a and a.startswith("--include=") for a in args)
    assert any("dll" in a and a.startswith("--include=") for a in args)


def test_detector_cache_invalidation_visible_across_subsystems():
    """Ensures invalidating one ClamEngineDetector clears the shared cache globally."""
    d_gui = ClamEngineDetector()
    d_scanner = ClamEngineDetector()
    d_gui._cached_version = (9999999999.0, {"clamav_version": "ClamAV 1.5.5"})
    assert d_scanner._cached_version[1]["clamav_version"] == "ClamAV 1.5.5"
    d_scanner.invalidate_cache()
    assert d_gui._cached_version is None
