"""
Integration tests for end-to-end threat scan -> quarantine -> verify -> restore flow.
"""

import hashlib
import os
from unittest.mock import MagicMock

import pytest

from pyegclamui.core.quarantine import QuarantineManager
from pyegclamui.core.scanner import ClamScanner

pytestmark = pytest.mark.integration


def test_scan_quarantine_and_restore_roundtrip(tmp_path, monkeypatch):
    """Verifies a flagged file is isolated (0o600 + SHA-256) and restores byte-exact."""
    vault_dir = tmp_path / "vault"
    target_dir = tmp_path / "downloads"
    target_dir.mkdir()
    infected = target_dir / "dropper.exe"
    payload = b"simulated-malware-bytes-12345"
    infected.write_bytes(payload)
    expected_sha = hashlib.sha256(payload).hexdigest()

    scanner = ClamScanner()
    scanner.quarantine_mgr = QuarantineManager(quarantine_dir=vault_dir)
    monkeypatch.setattr(scanner.detector, "check_daemon_socket", lambda: (False, "Offline"))
    monkeypatch.setattr(scanner.detector, "get_clamscan_path", lambda: "/usr/bin/clamscan")
    monkeypatch.setattr("pyegclamui.core.scanner.log_scan_report", lambda **kw: None)

    orig_action = scanner.config.get("preferences", "action_on_threat")
    try:
        scanner.config.set("preferences", "action_on_threat", 3)  # Quarantine
        proc = MagicMock()
        proc.stdout.readline.side_effect = [
            f"{infected}: Win.Test.Sample FOUND\n",
            "Scanned files: 1\n",
            "Infected files: 1\n",
            "",
        ]
        proc.returncode = 1
        monkeypatch.setattr("pyegclamui.core.scanner.spawn_hidden_process", lambda *a, **kw: proc)

        threats = []
        report = scanner.scan("Custom Scan", [str(target_dir)], on_threat=threats.append, prefer_daemon=False)

        assert report.threats_found == 1
        assert threats[0]["action"] == "Quarantined"
        assert not infected.exists()

        items = scanner.quarantine_mgr.list_items()
        assert len(items) == 1
        item = items[0]
        assert item.sha256 == expected_sha
        if os.name != "nt":
            q_file = vault_dir / item.quarantined_filename
            assert (q_file.stat().st_mode & 0o777) == 0o600

        # Restore back to original path and verify byte-exact integrity
        ok, msg = scanner.quarantine_mgr.restore_item(item.item_id)
        assert ok is True, msg
        assert infected.read_bytes() == payload
        assert scanner.quarantine_mgr.list_items() == []
    finally:
        scanner.config.set("preferences", "action_on_threat", orig_action)
