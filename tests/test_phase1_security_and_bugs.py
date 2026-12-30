"""
Regression tests for Phase 1 critical bugs and security hardening.
"""

import os
import plistlib
import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from pyegclamui.core.autostart import AutoStartManager
from pyegclamui.core.daemon import ClamDaemonClient
from pyegclamui.core.quarantine import QuarantineManager
from pyegclamui.core.scanner import ClamScanner
from pyegclamui.core.service_manager import ClamDaemonServiceManager
from pyegclamui.core.setup_engine import CLAMAV_WINDOWS_VERSION, ClamEngineInstaller
from pyegclamui.core.telemetry import TelemetryManager, sanitize_log_text
from pyegclamui.core.updater import ClamUpdater, GlobalUpdatePipeline


def test_daemon_rejects_control_char_injection():
    client = ClamDaemonClient()
    results = client.scan_path("/tmp/safe\nSHUTDOWN\n")
    assert len(results) == 1
    assert results[0]["status"] == "ERROR"
    assert "control characters" in results[0]["error"].lower()


def test_daemon_parses_error_with_colon():
    line = "/secret/file: Can't open file: Permission denied ERROR"
    parsed = ClamDaemonClient.parse_response_line(line)
    assert parsed["status"] == "ERROR"
    assert parsed["path"] == "/secret/file"
    assert "Permission denied" in parsed["error"]


def test_scanner_nonzero_exit_code_not_false_clean(monkeypatch):
    scanner = ClamScanner()
    monkeypatch.setattr(scanner.detector, "check_daemon_socket", lambda: (False, "Offline"))
    monkeypatch.setattr(scanner.detector, "get_clamscan_path", lambda: "/usr/bin/clamscan")
    monkeypatch.setattr("pyegclamui.core.scanner.log_scan_report", lambda **kw: None)

    proc = MagicMock()
    proc.stdout.readline.side_effect = ["LibClamAV Error: No supported database files found\n", ""]
    proc.returncode = 2
    monkeypatch.setattr("pyegclamui.core.scanner.spawn_hidden_process", lambda *a, **kw: proc)

    report = scanner.scan("Quick Scan", ["/tmp/a", "/tmp/b"], prefer_daemon=False)
    assert report.scanned_files == 0
    assert report.errors_count >= 1
    assert report.summary_text.startswith("Error:")


def test_scanner_trash_failure_does_not_permanently_delete(monkeypatch):
    with tempfile.TemporaryDirectory() as tmp:
        target = Path(tmp) / "sample.bin"
        target.write_text("dummy", encoding="utf-8")

        scanner = ClamScanner()
        with patch("send2trash.send2trash", side_effect=OSError("no trash")):
            action = scanner._remediate_threat(str(target), "Test.Threat", action_preference=2)

        assert "Trash Failed" in action
        assert target.exists()


def test_quarantine_refuses_symlink_and_blocks_traversal():
    with tempfile.TemporaryDirectory() as tmp:
        vault = Path(tmp) / "vault"
        outside = Path(tmp) / "outside.txt"
        outside.write_text("real data", encoding="utf-8")
        link = Path(tmp) / "evil_link.txt"
        link.symlink_to(outside)

        mgr = QuarantineManager(quarantine_dir=vault)
        assert mgr.quarantine_file(str(link), "Test.Threat") is None
        assert outside.exists()

        assert mgr._resolve_within_vault("../../etc/passwd") is None
        assert mgr._resolve_within_vault("sub/file.quarantine") is None


@pytest.mark.skipif(os.name == "nt", reason="POSIX mode bits test")
def test_quarantine_sets_0600_permissions():
    with tempfile.TemporaryDirectory() as tmp:
        vault = Path(tmp) / "vault"
        src = Path(tmp) / "threat.bin"
        src.write_bytes(b"payload")
        os.chmod(src, 0o755)

        mgr = QuarantineManager(quarantine_dir=vault)
        item = mgr.quarantine_file(str(src), "Test.Threat")
        assert item is not None
        q_file = vault / item.quarantined_filename
        assert (q_file.stat().st_mode & 0o777) == 0o600


def test_autostart_macos_plist_escapes_special_chars(monkeypatch):
    with tempfile.TemporaryDirectory() as tmp:
        plist_path = Path(tmp) / "test.plist"
        monkeypatch.setattr(AutoStartManager, "_get_macos_plist_file", classmethod(lambda cls: plist_path))
        monkeypatch.setattr("sys.executable", "/opt/My & <App>/python3")

        assert AutoStartManager._set_enabled_macos(True) is True
        parsed = plistlib.loads(plist_path.read_bytes())
        assert parsed["ProgramArguments"][0] == "/opt/My & <App>/python3"


def test_telemetry_rejects_invalid_firebase_project_id():
    mgr = TelemetryManager()
    orig = mgr.config.get("telemetry", "firebase_project_id")
    try:
        mgr.config.set("telemetry", "firebase_project_id", "evil.example.com/path#")
        ok, msg = mgr._post_firestore_document("telemetry", {"client_id": "Guest12345678"})
        assert ok is False
        assert "invalid" in msg.lower()
    finally:
        mgr.config.set("telemetry", "firebase_project_id", orig)


def test_sanitize_log_text_scrubs_email_and_ip():
    raw = "user=alice@example.com remote=192.168.1.42 local=127.0.0.1"
    cleaned = sanitize_log_text(raw)
    assert "alice@example.com" not in cleaned
    assert "<email>" in cleaned
    assert "192.168.1.42" not in cleaned
    assert "<ip>" in cleaned
    assert "127.0.0.1" in cleaned


def test_service_manager_handles_none_latency_safely():
    mgr = ClamDaemonServiceManager()
    with patch.object(mgr.client, "check_connection_with_latency", return_value=(True, "TCP (127.0.0.1:3310)", None)):
        status = mgr.get_status()
        assert status["online"] is True
        assert status["latency_label"] == "N/A"
        assert "None" not in status["description"]


def test_service_manager_ps_escaping():
    assert ClamDaemonServiceManager._escape_ps_single_quoted("C:\\O'Brien\r\n") == "C:\\O''Brien"
    assert ClamDaemonServiceManager._escape_ps_double_quoted('C:\\a"b\n') == 'C:\\a\\"b'


def test_global_update_pipeline_reports_failure_when_freshclam_fails(monkeypatch):
    mock_updater = MagicMock(spec=ClamUpdater)
    mock_updater.detector = MagicMock()
    mock_updater.detector.get_engine_version.return_value = {"clamav_version": "1.5.5"}
    mock_updater.run_update.return_value = (False, "Network unreachable")

    pipeline = GlobalUpdatePipeline(clam_updater=mock_updater)
    with patch("subprocess.Popen") as mock_popen:
        mock_proc = MagicMock()
        mock_proc.stdout.readline.side_effect = ["Already up to date.\n", ""]
        mock_proc.returncode = 0
        mock_popen.return_value = mock_proc

        ok, summary, _ = pipeline.run_pipeline()
        assert ok is False
        assert "Check Failed" in summary


def test_updater_unparseable_date_returns_false():
    updater = ClamUpdater()
    with patch.object(
        updater.detector,
        "get_engine_version",
        return_value={"installed": True, "db_version": "123", "db_date": "garbage-date"},
    ):
        is_recent, msg = updater.is_database_recent()
        assert is_recent is False
        assert "parse" in msg.lower()


def test_setup_engine_pins_latest_stable_clamav():
    assert CLAMAV_WINDOWS_VERSION == "1.5.5"
    assert "1.5.5" in ClamEngineInstaller.FALLBACK_MSI_URL
