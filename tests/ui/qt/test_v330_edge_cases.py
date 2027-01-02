"""
Comprehensive edge-case regression suite for pyEGClamUI v3.3.0.
Covers security boundaries, race/cancellation paths, parsing edge cases,
installer verification, config concurrency, and GUI lifecycle flows.
"""

import json
import os
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import psutil
import pytest
from PySide6.QtCore import QProcess
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QMessageBox

from pyegclamui.core.config import AppPaths, Config
from pyegclamui.core.daemon import ClamDaemonClient
from pyegclamui.core.logger import TimestampedFileHandler
from pyegclamui.core.monitor import DebouncedScanHandler, RealTimeGuard
from pyegclamui.core.quarantine import QuarantineManager
from pyegclamui.core.scanner import ClamScanner
from pyegclamui.core.service_manager import ClamDaemonServiceManager
from pyegclamui.core.setup_engine import ClamEngineInstaller
from pyegclamui.core.telemetry import TelemetryManager, sanitize_log_text
from pyegclamui.core.updater import ClamUpdater, GlobalUpdatePipeline
from pyegclamui.gui.issue_dialog import IssueDialog
from pyegclamui.gui.main_window import MainWindow
from pyegclamui.gui.scan_dialog import ScanDialog
from pyegclamui.gui.tk_app import TkinterApp
from pyegclamui.gui.update_dialog import ClamGlobalUpdateDialog


# ---------------------------------------------------------------------------
# 1. ClamDaemonClient edge cases
# ---------------------------------------------------------------------------
def test_daemon_parse_found_with_colon_space_in_path():
    line = "/home/user/notes: v2/sample.bin: Eicar-Test-Signature FOUND"
    parsed = ClamDaemonClient.parse_response_line(line)
    assert parsed["status"] == "FOUND"
    assert parsed["path"] == "/home/user/notes: v2/sample.bin"
    assert parsed["threat"] == "Eicar-Test-Signature"


@pytest.mark.parametrize("bad_path", ["/tmp/a\r\nPING", "/tmp/a\x00evil", "/tmp/a\nSHUTDOWN"])
def test_daemon_rejects_all_control_chars(bad_path):
    client = ClamDaemonClient()
    res = client.scan_path(bad_path)
    assert len(res) == 1
    assert res[0]["status"] == "ERROR"
    assert "control characters" in res[0]["error"].lower()


def test_daemon_scan_path_reassembles_fragmented_chunks():
    client = ClamDaemonClient()
    mock_sock = MagicMock()
    mock_sock.__enter__.return_value = mock_sock
    mock_sock.recv.side_effect = [
        b"/tmp/f1: O",
        b"K\x00/tmp/f2: Eicar FOUND\n/tmp/f3: OK",
        b"",
    ]
    with patch.object(client, "_create_socket", return_value=mock_sock):
        results = client.scan_path("/tmp")
    assert [r["status"] for r in results] == ["OK", "FOUND", "OK"]
    assert results[0]["path"] == "/tmp/f1"
    assert results[1]["threat"] == "Eicar"
    assert results[2]["path"] == "/tmp/f3"


def test_daemon_scan_stream_multi_chunk_response():
    client = ClamDaemonClient()
    mock_sock = MagicMock()
    mock_sock.__enter__.return_value = mock_sock
    mock_sock.recv.side_effect = [b"stream: Eicar-", b"Sig FOUND\x00"]
    with patch.object(client, "_create_socket", return_value=mock_sock):
        res = client.scan_stream(b"hello")
    assert res["status"] == "FOUND"
    assert res["threat"] == "Eicar-Sig"


def test_daemon_check_connection_with_latency_online():
    client = ClamDaemonClient()
    mock_sock = MagicMock()
    mock_sock.__enter__.return_value = mock_sock
    mock_sock.recv.return_value = b"PONG\n"
    with (
        patch.object(client, "_resolve_socket_target", return_value=(None, ("127.0.0.1", 3310))),
        patch.object(client, "_create_socket", return_value=mock_sock),
    ):
        online, desc, lat = client.check_connection_with_latency()
    assert online is True
    assert "127.0.0.1:3310" in desc
    assert isinstance(lat, float) and lat >= 0.1


# ---------------------------------------------------------------------------
# 2. ClamScanner edge cases
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("bad_size", [None, "abc", 0, -5])
def test_scanner_build_args_handles_invalid_max_filesize(monkeypatch, bad_size):
    scanner = ClamScanner()
    monkeypatch.setattr(scanner.detector, "get_clamscan_path", lambda: "/usr/bin/clamscan")
    orig = scanner.config.get("scan_settings", "max_file_size_mb")
    try:
        scanner.config.set("scan_settings", "max_file_size_mb", bad_size)
        args = scanner.build_clamscan_args(["/tmp/target"])
        assert "/tmp/target" in args
        if bad_size == "abc":
            assert "--max-filesize=50M" in args
        else:
            assert not any(a.startswith("--max-filesize=") for a in args)
    finally:
        scanner.config.set("scan_settings", "max_file_size_mb", orig)


def test_scanner_exit_0_with_zero_files_does_not_fabricate_count(monkeypatch):
    scanner = ClamScanner()
    monkeypatch.setattr(scanner.detector, "check_daemon_socket", lambda: (False, "Offline"))
    monkeypatch.setattr(scanner.detector, "get_clamscan_path", lambda: "/usr/bin/clamscan")
    monkeypatch.setattr("pyegclamui.core.scanner.log_scan_report", lambda **kw: None)

    proc = MagicMock()
    proc.stdout.readline.side_effect = ["Scanned files: 0\n", ""]
    proc.returncode = 0
    monkeypatch.setattr("pyegclamui.core.scanner.spawn_hidden_process", lambda *a, **kw: proc)

    report = scanner.scan("Custom Scan", ["/tmp/a", "/tmp/b"], prefer_daemon=False)
    assert report.scanned_files == 0
    assert report.errors_count == 0
    assert not report.summary_text.startswith("Error:")


def test_scanner_exit_1_with_threat_is_not_engine_error(monkeypatch):
    scanner = ClamScanner()
    monkeypatch.setattr(scanner.detector, "check_daemon_socket", lambda: (False, "Offline"))
    monkeypatch.setattr(scanner.detector, "get_clamscan_path", lambda: "/usr/bin/clamscan")
    monkeypatch.setattr("pyegclamui.core.scanner.log_scan_report", lambda **kw: None)
    monkeypatch.setattr(scanner, "_remediate_threat", lambda *a: "Reported")

    proc = MagicMock()
    proc.stdout.readline.side_effect = ["/tmp/eicar: Eicar FOUND\n", "Scanned files: 1\n", ""]
    proc.returncode = 1
    monkeypatch.setattr("pyegclamui.core.scanner.spawn_hidden_process", lambda *a, **kw: proc)

    report = scanner.scan("Quick Scan", ["/tmp/eicar"], prefer_daemon=False)
    assert report.threats_found == 1
    assert report.errors_count == 0
    assert not report.summary_text.startswith("Error:")


def test_scanner_exit_2_captures_raw_error_line(monkeypatch):
    scanner = ClamScanner()
    monkeypatch.setattr(scanner.detector, "check_daemon_socket", lambda: (False, "Offline"))
    monkeypatch.setattr(scanner.detector, "get_clamscan_path", lambda: "/usr/bin/clamscan")
    monkeypatch.setattr("pyegclamui.core.scanner.log_scan_report", lambda **kw: None)

    proc = MagicMock()
    proc.stdout.readline.side_effect = ["ERROR: Could not connect to clamd\n", ""]
    proc.returncode = 2
    monkeypatch.setattr("pyegclamui.core.scanner.spawn_hidden_process", lambda *a, **kw: proc)

    report = scanner.scan("Quick Scan", ["/tmp/x"], prefer_daemon=False)
    assert "Could not connect to clamd" in report.summary_text
    assert report.errors_count == 1


def test_scanner_running_process_targets_handles_all_psutil_errors(tmp_path):
    exe_ok = tmp_path / "good_bin"
    exe_ok.write_bytes(b"ok")

    class _RaiseProc:
        def __init__(self, exc):
            self._exc = exc

        @property
        def info(self):
            raise self._exc

    fake_procs = [
        _RaiseProc(psutil.NoSuchProcess(pid=1)),
        _RaiseProc(psutil.ZombieProcess(pid=2)),
        _RaiseProc(psutil.AccessDenied(pid=3)),
        SimpleNamespace(info={"pid": 4, "exe": str(tmp_path / "missing_file")}),
        SimpleNamespace(info={"pid": 5, "exe": str(exe_ok)}),
    ]
    scanner = ClamScanner()
    with patch("psutil.process_iter", return_value=fake_procs):
        targets, skipped = scanner.get_running_process_targets()
    assert targets == [str(exe_ok.resolve())]
    assert skipped == 4


# ---------------------------------------------------------------------------
# 3. QuarantineManager edge cases
# ---------------------------------------------------------------------------
def test_quarantine_safe_filename_and_traversal_manifest(tmp_path):
    mgr = QuarantineManager(quarantine_dir=tmp_path)
    assert mgr._safe_filename("...") == "item"
    assert "/" not in mgr._safe_filename("../../etc/passwd")
    assert len(mgr._safe_filename("a" * 300)) <= 120

    # Tampered metadata pointing outside vault must be ignored by list/restore/delete
    bad_meta = tmp_path / "deadbeef_evil.json"
    bad_meta.write_text(
        json.dumps(
            {
                "id": "deadbeef",
                "original_path": str(tmp_path / "orig.txt"),
                "threat_name": "Evil",
                "quarantine_date": "2026-12-30 00:00:00",
                "file_size_bytes": 10,
                "sha256": "0" * 64,
                "quarantined_filename": "../../etc/passwd",
            }
        ),
        encoding="utf-8",
    )
    assert mgr.list_items() == []
    ok_res, msg_res = mgr.restore_item("deadbeef")
    assert not ok_res and "outside vault" in msg_res
    ok_del, msg_del = mgr.delete_item("deadbeef")
    assert not ok_del and "outside vault" in msg_del


def test_quarantine_rollback_on_metadata_replace_failure(tmp_path):
    vault = tmp_path / "vault"
    src = tmp_path / "malware.bin"
    src.write_bytes(b"payload")
    mgr = QuarantineManager(quarantine_dir=vault)

    with patch("pyegclamui.core.quarantine.os.replace", side_effect=OSError("disk full")):
        item = mgr.quarantine_file(str(src), "Test.Threat")

    assert item is None
    assert src.exists()
    assert list(vault.glob("*.quarantine")) == []


@pytest.mark.skipif(os.name == "nt", reason="POSIX mode bits test")
def test_quarantine_metadata_json_0600_perms(tmp_path):
    vault = tmp_path / "vault"
    src = tmp_path / "sample.bin"
    src.write_bytes(b"abc")
    mgr = QuarantineManager(quarantine_dir=vault)
    item = mgr.quarantine_file(str(src), "Threat")
    assert item is not None
    meta_files = list(vault.glob("*.json"))
    assert len(meta_files) == 1
    assert (meta_files[0].stat().st_mode & 0o777) == 0o600


# ---------------------------------------------------------------------------
# 4. Config edge cases
# ---------------------------------------------------------------------------
def _make_isolated_config(tmp_path: Path) -> Config:
    cfg = Config.__new__(Config)
    cfg.config_file = tmp_path / "config.json"
    cfg._lock = threading.RLock()
    cfg._defer_save = False
    cfg._dirty = False
    cfg.data = {}
    cfg.load()
    return cfg


def test_config_handles_root_json_array(tmp_path):
    cfg_file = tmp_path / "config.json"
    cfg_file.write_text("[1, 2, 3]", encoding="utf-8")
    cfg = _make_isolated_config(tmp_path)
    assert isinstance(cfg.data, dict)
    assert cfg.get("preferences", "theme") == "dark"


def test_config_nested_batch_and_flush_on_exception(tmp_path):
    cfg = _make_isolated_config(tmp_path)
    saves = 0
    orig_replace = os.replace

    def count_replace(s, d):
        nonlocal saves
        saves += 1
        return orig_replace(s, d)

    with patch("pyegclamui.core.config.os.replace", side_effect=count_replace):
        with pytest.raises(RuntimeError):
            with cfg.batch():
                cfg.set("scan_settings", "max_file_size_mb", 77)
                with cfg.batch():
                    cfg.set("scan_settings", "max_recursion", 9)
                assert saves == 0
                raise RuntimeError("boom")
    assert saves == 1
    assert cfg.get("scan_settings", "max_file_size_mb") == 77
    assert cfg.get("scan_settings", "max_recursion") == 9


def test_config_multithreaded_sets_remain_valid_json(tmp_path):
    cfg = _make_isolated_config(tmp_path)
    errors = []

    def worker(idx):
        try:
            for j in range(15):
                cfg.set("scan_settings", f"k_{idx}", j)
        except Exception as exc:
            errors.append(exc)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert errors == []
    reloaded = json.loads(cfg.config_file.read_text(encoding="utf-8"))
    for i in range(4):
        assert reloaded["scan_settings"][f"k_{i}"] == 14


def test_config_set_recovers_from_scalar_intermediate(tmp_path):
    cfg = _make_isolated_config(tmp_path)
    cfg.data["preferences"] = "broken-scalar"
    cfg.set("preferences", "theme", "light")
    assert cfg.get("preferences", "theme") == "light"


@pytest.mark.skipif(os.name == "nt", reason="POSIX mode bits test")
def test_app_paths_safe_mkdir_0700(tmp_path):
    d = tmp_path / "restricted"
    AppPaths._safe_mkdir(d, restrict_perms=True)
    assert (d.stat().st_mode & 0o777) == 0o700


# ---------------------------------------------------------------------------
# 5. ServiceManager & SetupEngine edge cases
# ---------------------------------------------------------------------------
def test_service_manager_linux_stops_on_pkexec_cancel_126():
    mgr = ClamDaemonServiceManager()
    calls = []

    def fake_run(cmd, **kwargs):
        calls.append(cmd)
        return SimpleNamespace(returncode=126, stdout="", stderr="cancelled")

    with (
        patch("shutil.which", return_value="/usr/bin/pkexec"),
        patch("pyegclamui.core.service_manager.run_hidden_process", side_effect=fake_run),
    ):
        ok, msg = mgr._activate_linux(lambda _: None)
    assert ok is False
    assert "cancelled" in msg.lower()
    assert len(calls) == 1


def test_setup_engine_msi_aborts_on_bad_magic():
    installer = ClamEngineInstaller()
    fake_resp = MagicMock()
    fake_resp.__enter__.return_value = fake_resp
    fake_resp.headers = {"Content-Length": "4"}
    fake_resp.read.side_effect = [b"NOPE", b""]

    with patch("urllib.request.urlopen", return_value=fake_resp):
        ok, msg = installer._install_via_msi()
    assert ok is False
    assert "invalid" in msg.lower() or "corrupted" in msg.lower()


def test_setup_engine_msi_aborts_on_sha256_mismatch():
    installer = ClamEngineInstaller()
    fake_resp = MagicMock()
    fake_resp.__enter__.return_value = fake_resp
    fake_resp.headers = {"Content-Length": "8"}
    fake_resp.read.side_effect = [b"\xD0\xCF\x11\xE0\x00\x00\x00\x00", b""]

    with (
        patch("urllib.request.urlopen", return_value=fake_resp),
        patch.object(ClamEngineInstaller, "fetch_release_asset_sha256", return_value="0" * 64),
    ):
        ok, msg = installer._install_via_msi()
    assert ok is False
    assert "mismatch" in msg.lower()


def test_setup_engine_msi_aborts_on_authenticode_failure():
    installer = ClamEngineInstaller()
    fake_resp = MagicMock()
    fake_resp.__enter__.return_value = fake_resp
    fake_resp.headers = {"Content-Length": "8"}
    fake_resp.read.side_effect = [b"\xD0\xCF\x11\xE0\x00\x00\x00\x00", b""]

    with (
        patch("urllib.request.urlopen", return_value=fake_resp),
        patch.object(ClamEngineInstaller, "fetch_release_asset_sha256", return_value=None),
        patch.object(ClamEngineInstaller, "verify_windows_authenticode", return_value=(False, "NotSigned")),
    ):
        ok, msg = installer._install_via_msi()
    assert ok is False
    assert "notsigned" in msg.lower()


# ---------------------------------------------------------------------------
# 6. GlobalUpdatePipeline edge cases
# ---------------------------------------------------------------------------
def test_pipeline_skips_pip_when_frozen_or_non_venv():
    mock_updater = MagicMock(spec=ClamUpdater)
    mock_updater.detector = MagicMock()
    mock_updater.detector.get_engine_version.return_value = {"clamav_version": "1.5.5"}
    mock_updater.run_update.return_value = (True, "OK")
    pipeline = GlobalUpdatePipeline(clam_updater=mock_updater)

    spawned = []

    def fake_popen(cmd, **kwargs):
        spawned.append(cmd)
        proc = MagicMock()
        proc.stdout.readline.side_effect = ["Already up to date.\n", ""]
        proc.returncode = 0
        return proc

    with (
        patch("sys.frozen", True, create=True),
        patch("subprocess.Popen", side_effect=fake_popen),
    ):
        ok, summary, _ = pipeline.run_pipeline()
    assert ok is True
    assert "Frozen" in summary
    assert not any("pip" in c for c in spawned)


def test_pipeline_skips_pip_outside_venv():
    mock_updater = MagicMock(spec=ClamUpdater)
    mock_updater.detector = MagicMock()
    mock_updater.detector.get_engine_version.return_value = {"clamav_version": "1.5.5"}
    mock_updater.run_update.return_value = (True, "OK")
    pipeline = GlobalUpdatePipeline(clam_updater=mock_updater)

    with (
        patch("sys.prefix", "/usr"),
        patch("sys.base_prefix", "/usr"),
        patch("subprocess.Popen") as mock_popen,
    ):
        mock_proc = MagicMock()
        mock_proc.stdout.readline.side_effect = ["Already up to date.\n", ""]
        mock_proc.returncode = 0
        mock_popen.return_value = mock_proc
        ok, summary, _ = pipeline.run_pipeline()

    assert ok is True
    assert "non-venv" in summary


def test_pipeline_sets_git_terminal_prompt_zero():
    mock_updater = MagicMock(spec=ClamUpdater)
    mock_updater.detector = MagicMock()
    mock_updater.detector.get_engine_version.return_value = {"clamav_version": "1.5.5"}
    mock_updater.run_update.return_value = (True, "OK")
    pipeline = GlobalUpdatePipeline(clam_updater=mock_updater)

    envs = []

    def fake_popen(cmd, env=None, **kwargs):
        if cmd[0] == "git":
            envs.append(env)
        proc = MagicMock()
        proc.stdout.readline.side_effect = ["Already up to date.\n", ""]
        proc.returncode = 0
        return proc

    with patch("subprocess.Popen", side_effect=fake_popen):
        pipeline.run_pipeline()
    assert envs and envs[0].get("GIT_TERMINAL_PROMPT") == "0"


# ---------------------------------------------------------------------------
# 7. Telemetry sanitization edge cases
# ---------------------------------------------------------------------------
def test_sanitize_log_text_preserves_generic_words_and_masks_user_path(monkeypatch):
    monkeypatch.setenv("USER", "john")
    raw = "app log /home/john/secret.txt johnson /Users/JOHN/file.doc"
    cleaned = sanitize_log_text(raw)
    assert "app log" in cleaned
    assert "johnson" in cleaned
    assert "/home/<user>/secret.txt" in cleaned
    assert "/Users/<user>/file.doc" in cleaned


@pytest.mark.parametrize("bad_id", ["", "UPPER", "ab", "a/b/c", "https://evil.com"])
def test_telemetry_rejects_invalid_project_ids(bad_id):
    mgr = TelemetryManager()
    orig = mgr.config.get("telemetry", "firebase_project_id")
    try:
        mgr.config.set("telemetry", "firebase_project_id", bad_id)
        ok, msg = mgr._post_firestore_document("telemetry", {"client_id": "Guest12345678"})
        assert ok is False
    finally:
        mgr.config.set("telemetry", "firebase_project_id", orig)


# ---------------------------------------------------------------------------
# 8. Monitor & Logger edge cases
# ---------------------------------------------------------------------------
def test_realtime_guard_stop_when_never_started():
    guard = RealTimeGuard()
    guard.stop()  # must not raise
    assert guard.is_active is False


def test_timestamped_logger_rotates_on_memory_byte_cap(tmp_path):
    import logging

    handler = TimestampedFileHandler(log_dir=tmp_path, log_type="test", max_bytes=40)
    try:
        first_path = handler.current_path
        rec = logging.LogRecord("test", logging.ERROR, __file__, 1, "x" * 50, (), None)
        handler.emit(rec)
        handler.emit(rec)
        assert len(list(tmp_path.glob("*-test*.log"))) >= 2 or handler.current_path != first_path
    finally:
        handler.close()


# ---------------------------------------------------------------------------
# 9. GUI edge cases
# ---------------------------------------------------------------------------
def test_update_dialog_stage3_signatures_updated_caps_at_85(qapp):
    dlg = ClamGlobalUpdateDialog(auto_start=False)
    dlg.on_stage_changed(3, 4, "Updating Signatures")
    dlg.on_progress_changed(60, "")
    dlg.on_progress_changed(100, "Signatures updated successfully.")
    assert dlg.progress_bar.value() == 85
    dlg.close()


def test_update_dialog_restart_uses_module_for_dunder_main(qapp):
    dlg = ClamGlobalUpdateDialog(auto_start=False)
    with (
        patch("sys.argv", ["/some/path/pyegclamui/__main__.py", "--minimized"]),
        patch.object(QProcess, "startDetached") as mock_start,
        patch.object(QGuiApplication, "quit") as mock_quit,
    ):
        dlg.on_restart_clicked()
        args = mock_start.call_args[0][1]
        assert args[:2] == ["-m", "pyegclamui"]
        mock_quit.assert_called_once()
    dlg.close()


def test_main_window_socket_validation_and_email_clear(qapp):
    win = MainWindow()
    orig_host = win.config.get("scan_settings", "clamd_tcp_host")
    orig_port = win.config.get("scan_settings", "clamd_tcp_port")
    orig_sock = win.config.get("scan_settings", "clamd_unix_socket")
    orig_email = win.config.get("user_profile", "email")
    orig_uid = win.config.get("user_profile", "user_id")
    try:
        # 1. Invalid port keeps previous port and warns
        win.config.set("scan_settings", "clamd_tcp_port", 3310)
        win.txt_clamd_socket.setText("127.0.0.1:99999")
        with (
            patch.object(QMessageBox, "warning") as mock_warn,
            patch.object(QMessageBox, "information"),
        ):
            win.on_save_settings_clicked()
        mock_warn.assert_called_once()
        assert win.config.get("scan_settings", "clamd_tcp_port") == 3310

        # 2. Windows drive-letter socket path preserved as unix socket string
        win.txt_clamd_socket.setText(r"C:\clamav\clamd.sock")
        with patch.object(QMessageBox, "information"):
            win.on_save_settings_clicked()
        assert win.config.get("scan_settings", "clamd_unix_socket") == r"C:\clamav\clamd.sock"

        # 3. Switching from email to Guest ID clears stale email
        win.txt_user_id.setText("alice@example.com")
        with patch.object(QMessageBox, "information"):
            win.on_save_settings_clicked()
        assert win.config.get("user_profile", "email") == "alice@example.com"

        win.txt_user_id.setText("Guest12345678")
        with patch.object(QMessageBox, "information"):
            win.on_save_settings_clicked()
        assert win.config.get("user_profile", "email") == ""
        assert win.config.get("user_profile", "is_anonymous") is True
    finally:
        win.config.set("scan_settings", "clamd_tcp_host", orig_host)
        win.config.set("scan_settings", "clamd_tcp_port", orig_port)
        win.config.set("scan_settings", "clamd_unix_socket", orig_sock)
        win.config.set("user_profile", "email", orig_email)
        win.config.set("user_profile", "user_id", orig_uid)
        win.close()


def test_main_window_close_without_tray_quits_app(qapp):
    win = MainWindow()
    orig = win.config.get("preferences", "close_to_tray")
    fake_tray = MagicMock()
    win.set_tray(fake_tray)
    try:
        win.config.set("preferences", "close_to_tray", False)
        with patch.object(QApplication.instance(), "quit") as mock_quit:
            win.close()
        fake_tray.hide.assert_called_once()
        mock_quit.assert_called_once()
    finally:
        win.config.set("preferences", "close_to_tray", orig)


def test_scan_dialog_reject_stops_worker(qapp):
    dlg = ScanDialog(None, "Quick Scan", ["/tmp"], auto_start=False)
    dlg.scanner.is_running = True
    with patch.object(dlg.scanner, "stop") as mock_stop:
        dlg.reject()
    mock_stop.assert_called_once()


def test_scan_dialog_partial_warning_display(qapp):
    from pyegclamui.core.scanner import ScanReport

    dlg = ScanDialog(None, "Quick Scan", ["/tmp"], auto_start=False)
    report = ScanReport(scan_type="Quick Scan")
    report.scanned_files = 12
    report.errors_count = 1
    report.summary_text = (
        "Warning: Scan completed with unreadable or skipped items (Permission denied)"
    )

    dlg.on_scan_completed(report)
    assert dlg.title_label.text() == "Scan Finished with Warnings"
    assert "Failed" not in dlg.title_label.text()
    assert dlg.current_file_label.text() == report.summary_text
    dlg.close()


def test_issue_dialog_closed_flag_prevents_emit_crash(qapp):
    dlg = IssueDialog()
    dlg.close()
    assert dlg._closed is True


def test_main_window_shows_cancel_button_when_bg_freshclam_running(qapp):
    win = MainWindow()
    try:
        win._apply_status_data({
            "audit": {"ready": True, "clamscan_path": "/usr/bin/clamscan", "version": {"clamav_version": "ClamAV 1.4.0"}},
            "is_recent": False,
            "db_status_msg": "Updating in background (freshclam running)...",
            "bg_updating": True,
            "cooldown_until": None,
            "d_status": {"online": False, "description": ""},
        })
        assert win.banner_title.text() == "Updating Virus Signatures..."
        assert win.update_btn.text() == "Cancel Update"
        assert win.update_btn.isEnabled() is True

        # Cool-down state shows clear banner
        win._apply_status_data({
            "audit": {"ready": True, "clamscan_path": "/usr/bin/clamscan", "version": {"clamav_version": "ClamAV 1.4.0"}},
            "is_recent": False,
            "db_status_msg": "Rate-limited (cool-down until 2099-01-01 00:00:00)",
            "bg_updating": False,
            "cooldown_until": "2099-01-01 00:00:00",
            "d_status": {"online": False, "description": ""},
        })
        assert win.banner_title.text() == "Signature Update on Cool-down"
        assert "2099-01-01 00:00:00" in win.banner_sub.text()
        assert win.update_btn.text() == "Check for Updates"
        assert win.update_btn.isEnabled() is True
    finally:
        win.close()


def test_tk_app_update_done_failure_and_close_cancel():
    app = TkinterApp.__new__(TkinterApp)
    app.event_queue = __import__("queue").Queue()
    app.event_queue.put(("update_done", "Update failed: offline", False))
    app.is_updating = True
    app.is_scanning = False
    app.btn_update_sig = MagicMock()
    app.val_db_status = MagicMock()
    app.updater = MagicMock()
    app.updater.is_database_recent.return_value = (False, "Unknown")
    app.root = MagicMock()
    app._log_maint = MagicMock()
    app._show_error = MagicMock()
    app._show_info = MagicMock()

    app._poll_event_queue()
    app._show_error.assert_called_once()
    app._show_info.assert_not_called()
    app.val_db_status.config.assert_called_once()

    app.is_updating = True
    app._on_close()
    app.updater.cancel.assert_called_once()
    app.root.destroy.assert_called_once()
