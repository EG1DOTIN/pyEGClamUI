"""
Comprehensive unit and headless UI tests covering small helpers, dialogs,
tray integration, icon rendering, CLI entry points, and async callbacks.
"""

import hashlib
import os
import sys
import threading
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QMessageBox, QSystemTrayIcon

from pyegclamui.core.config import AppPaths, Config
from pyegclamui.core.desktop_integration import LinuxDesktopManager
from pyegclamui.core.detector import ClamEngineDetector
from pyegclamui.core.logger import get_logger, open_log_folder
from pyegclamui.core.monitor import DebouncedScanHandler
from pyegclamui.core.quarantine import QuarantineItem
from pyegclamui.core.scanner import ClamScanner, ScanReport, cli_main as scanner_cli_main
from pyegclamui.core.setup_engine import ClamEngineInstaller, cli_main as setup_cli_main
from pyegclamui.core.telemetry import TelemetryManager
from pyegclamui.gui.icons import IconFactory
from pyegclamui.gui.issue_dialog import IssueDialog
from pyegclamui.gui.main_window import MainWindow
from pyegclamui.gui.platform_theme import apply_dark_titlebar, apply_window_theme
from pyegclamui.gui.scan_dialog import ScanDialog
from pyegclamui.gui.tray import SystemTrayManager
from pyegclamui.gui.update_dialog import ClamGlobalUpdateDialog
from pyegclamui.gui.welcome_dialog import WelcomeDialog


# ---------------------------------------------------------------------------
# 1. Core small helpers: config, desktop_integration, detector, logger, quarantine
# ---------------------------------------------------------------------------
def test_app_paths_root_assets_and_database(tmp_path):
    pkg_root = AppPaths.get_package_root()
    assert pkg_root.is_dir()
    assert AppPaths.get_asset_path("egav.png").name == "egav.png"
    icon_path = AppPaths.get_app_icon_path()
    assert icon_path.suffix.lower() in (".png", ".ico")
    db_dir = AppPaths.get_database_dir()
    assert isinstance(db_dir, Path)


def test_config_reset_defaults(tmp_path):
    cfg = Config.__new__(Config)
    cfg.config_file = tmp_path / "config.json"
    cfg._lock = threading.RLock()
    cfg._defer_save = False
    cfg._dirty = False
    cfg.data = {"preferences": {"theme": "light"}}
    cfg.reset_defaults()
    assert cfg.get("preferences", "theme") == "dark"
    assert cfg.config_file.is_file()


def test_linux_desktop_manager_is_linux():
    with patch("sys.platform", "linux"):
        assert LinuxDesktopManager.is_linux() is True
    with patch("sys.platform", "win32"):
        assert LinuxDesktopManager.is_linux() is False


def test_detector_windows_paths_and_active_db_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", "C:\\Users\\Test\\AppData\\Local")
    paths = ClamEngineDetector.get_standard_windows_paths()
    assert any("Program Files" in str(p) for p in paths)
    assert any("LOCALAPPDATA" not in str(p) and "ClamAV" in str(p) for p in paths)

    fake_db = tmp_path / "db"
    fake_db.mkdir()
    (fake_db / "daily.cvd").write_bytes(b"X" * 2048)
    det = ClamEngineDetector()
    with patch.object(ClamEngineDetector, "get_standard_database_directories", return_value=[fake_db]):
        assert det.get_active_database_dir() == fake_db


def test_logger_get_logger_and_open_log_folder(tmp_path, monkeypatch):
    log = get_logger("unit_test_helper")
    assert log.name == "pyegclamui.unit_test_helper"

    monkeypatch.setattr(AppPaths, "get_logs_dir", staticmethod(lambda: tmp_path))
    with (
        patch("sys.platform", "linux"),
        patch("pyegclamui.core.process.run_hidden_process") as mock_run,
    ):
        assert open_log_folder() is True
        assert mock_run.call_args[0][0][0] == "xdg-open"

    with (
        patch("sys.platform", "darwin"),
        patch("pyegclamui.core.process.run_hidden_process") as mock_run,
    ):
        assert open_log_folder() is True
        assert mock_run.call_args[0][0][0] == "open"


def test_quarantine_item_roundtrip():
    raw = {
        "id": "abc123",
        "original_path": "/tmp/bad.exe",
        "threat_name": "Eicar",
        "quarantine_date": "2026-12-30 12:00:00",
        "file_size_bytes": 42,
        "sha256": "deadbeef",
        "quarantined_filename": "abc123_bad.exe.quarantine",
        "status": "quarantined",
    }
    item = QuarantineItem.from_dict(raw)
    out = item.to_dict()
    assert out["id"] == "abc123"
    assert out["filename"] == "bad.exe"
    assert out["sha256"] == "deadbeef"


def test_monitor_on_moved_enqueues_dest_path():
    handler = DebouncedScanHandler(on_file_ready=lambda p: None, debounce_seconds=60.0)
    try:
        ev = SimpleNamespace(is_directory=False, src_path="/tmp/a.crdownload", dest_path="/tmp/a.exe")
        handler.on_moved(ev)
        assert "/tmp/a.exe" in handler.pending_files
        assert "/tmp/a.crdownload" not in handler.pending_files
    finally:
        handler.stop()


# ---------------------------------------------------------------------------
# 2. Scanner, SetupEngine & Telemetry helpers + CLIs
# ---------------------------------------------------------------------------
def test_scan_report_duration_seconds():
    r = ScanReport("Quick Scan")
    r.start_time = datetime.now() - timedelta(seconds=5)
    r.end_time = r.start_time + timedelta(seconds=2.5)
    assert r.duration_seconds() == 2.5


def test_scanner_scan_with_daemon_threat_ok_error(monkeypatch):
    scanner = ClamScanner()
    monkeypatch.setattr("pyegclamui.core.scanner.log_scan_report", lambda **kw: None)
    monkeypatch.setattr(scanner, "_remediate_threat", lambda *a: "Quarantined")
    monkeypatch.setattr(
        scanner.daemon_client,
        "scan_path",
        lambda *a, **kw: [
            {"status": "OK", "path": "/tmp/clean"},
            {"status": "FOUND", "path": "/tmp/bad", "threat": "Eicar"},
            {"status": "ERROR", "path": "/tmp/locked", "error": "Denied"},
        ],
    )
    threats = []
    progress = []
    statuses = []
    report = scanner.scan_with_daemon(
        "Quick Scan",
        ["/tmp"],
        on_progress=progress.append,
        on_threat=threats.append,
        on_status=statuses.append,
    )
    assert report.scanned_files == 1
    assert report.threats_found == 1
    assert report.errors_count == 1
    assert threats[0]["action"] == "Quarantined"
    assert progress == ["/tmp/clean"]
    assert statuses


def test_scanner_cli_main_memory_flag(capsys, monkeypatch):
    fake_report = ScanReport("Memory Scan")
    fake_report.scanned_files = 2
    monkeypatch.setattr(sys, "argv", ["pyegclamui-scan", "--memory"])
    with (
        patch.object(ClamScanner, "get_running_process_targets", return_value=(["/bin/ls"], 3)),
        patch.object(ClamScanner, "scan", return_value=fake_report),
    ):
        scanner_cli_main()
    out = capsys.readouterr().out
    assert "Skipped 3" in out
    assert "Files Scanned:   2" in out


def test_setup_engine_instructions_sha256_and_cli(tmp_path, capsys, monkeypatch):
    payload = b"hello clamav"
    f = tmp_path / "test.bin"
    f.write_bytes(payload)
    assert ClamEngineInstaller.compute_sha256(f) == hashlib.sha256(payload).hexdigest()

    for plat in ("linux", "darwin", "win32"):
        with patch("sys.platform", plat):
            instr = ClamEngineInstaller.get_platform_install_instructions()
            assert isinstance(instr, str) and len(instr) > 10

    monkeypatch.setattr(sys, "argv", ["pyegclamui-setup", "--check"])
    with patch.object(ClamEngineInstaller, "is_engine_installed", return_value=True):
        with pytest.raises(SystemExit) as exc:
            setup_cli_main()
        assert exc.value.code == 0
    assert "OK:" in capsys.readouterr().out

    with patch.object(ClamEngineInstaller, "is_engine_installed", return_value=False):
        with pytest.raises(SystemExit) as exc:
            setup_cli_main()
        assert exc.value.code == 1
    assert "NOT FOUND:" in capsys.readouterr().out


def test_telemetry_helpers_user_id_async_and_heartbeat():
    mgr = TelemetryManager()
    orig_uid = mgr.config.get("user_profile", "user_id")
    orig_enabled = mgr.config.get("telemetry", "enabled")
    orig_hb = mgr.config.get("telemetry", "last_active_heartbeat")
    try:
        mgr.config.set("user_profile", "user_id", "")
        uid = mgr.get_or_create_user_id()
        assert uid.startswith("Guest")

        mgr.config.set("telemetry", "enabled", False)
        cb_res = []
        mgr.send_telemetry_async(on_complete=lambda ok, msg: cb_res.append((ok, msg)))
        assert cb_res and cb_res[0][0] is False

        # Heartbeat not due when sent today
        today = datetime.now().strftime("%Y-%m-%d")
        mgr.config.set("telemetry", "enabled", True)
        mgr.config.set("telemetry", "last_active_heartbeat", today)
        with patch.object(mgr, "_post_firestore_document") as mock_post:
            mgr.send_heartbeat_if_due()
            mock_post.assert_not_called()

        # Issue report async completes via mocked sync call
        done = threading.Event()
        results = []
        with patch.object(mgr, "send_issue_report", return_value=(True, "sent")):
            mgr.send_issue_report_async(
                "bug",
                on_complete=lambda ok, m: (results.append((ok, m)), done.set()),
            )
            assert done.wait(2.0)
        assert results == [(True, "sent")]
    finally:
        mgr.config.set("user_profile", "user_id", orig_uid)
        mgr.config.set("telemetry", "enabled", orig_enabled)
        mgr.config.set("telemetry", "last_active_heartbeat", orig_hb)


# ---------------------------------------------------------------------------
# 3. GUI: IconFactory, platform_theme, SystemTrayManager
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "icon_name",
    [
        "quick_scan", "full_scan", "custom_scan", "memory_scan",
        "refresh", "restore", "delete", "stop", "save", "defaults",
        "browse", "settings", "shield", "shield_ok", "shield_warn",
        "shield_error", "info", "about", "nonexistent_icon",
    ],
)
def test_icon_factory_renders_all_icons(qapp, icon_name):
    pix = IconFactory.get_pixmap(icon_name, "#38bdf8", 24, dpr=1.0)
    assert not pix.isNull()
    assert pix.width() == 24
    icon = IconFactory.get_icon(icon_name, "#ffffff", 20)
    assert not icon.isNull()


def test_platform_theme_safe_on_none_and_both_modes(qapp):
    apply_window_theme(None, "dark")
    apply_window_theme(None, "light")
    apply_dark_titlebar(None)


def test_system_tray_manager_actions_and_notify(qapp):
    opened = []
    tray = SystemTrayManager(
        parent=None,
        on_open_dashboard=lambda: opened.append("open"),
        on_quick_scan=lambda: opened.append("scan"),
        on_check_updates=lambda: opened.append("update"),
        on_exit=lambda: opened.append("exit"),
        on_open_quarantine=lambda: opened.append("quarantine"),
        on_toggle_protection=lambda checked: opened.append(("toggle", checked)),
    )
    tray.set_protection_state(True)
    assert "Protected" in tray.toolTip()
    tray.set_protection_state(False)
    assert "Inactive" in tray.toolTip()

    tray.on_activated(QSystemTrayIcon.Trigger)
    tray.on_activated(QSystemTrayIcon.DoubleClick)
    assert opened.count("open") == 2

    orig_notif = tray.config.get("preferences", "notifications")
    try:
        tray.config.set("preferences", "notifications", False)
        with patch.object(tray, "showMessage") as mock_msg:
            tray.notify("Title", "Body")
            mock_msg.assert_not_called()

        tray.config.set("preferences", "notifications", True)
        with patch.object(tray, "showMessage") as mock_msg:
            tray.notify("Alert", "Threat!", is_warning=True)
            mock_msg.assert_called_once()
    finally:
        tray.config.set("preferences", "notifications", orig_notif)


# ---------------------------------------------------------------------------
# 4. GUI Dialogs: WelcomeDialog, IssueDialog, ScanDialog, UpdateDialog
# ---------------------------------------------------------------------------
def test_welcome_dialog_preview_and_select_offline(qapp):
    dlg = WelcomeDialog()
    orig_done = dlg.telemetry_mgr.config.get("preferences", "first_run_completed")
    orig_en = dlg.telemetry_mgr.config.get("telemetry", "enabled")
    try:
        with patch.object(QMessageBox, "information") as mock_info:
            dlg._preview_schema()
            mock_info.assert_called_once()
        dlg._select_mode("offline")
        assert dlg.selected_mode == "offline"
        assert dlg.telemetry_mgr.config.get("telemetry", "enabled") is False
    finally:
        dlg.telemetry_mgr.config.set("preferences", "first_run_completed", orig_done)
        dlg.telemetry_mgr.config.set("telemetry", "enabled", orig_en)
        dlg.close()


def test_issue_dialog_copy_preserves_description_and_validates_submit(qapp, monkeypatch):
    monkeypatch.setenv("USER", "alice")
    dlg = IssueDialog()
    dlg.txt_description.setPlainText("App crashed for alice@example.com on line 10")
    dlg.specs_summary = "• User path: /home/alice/file"
    with (
        patch.object(dlg.telemetry_mgr, "get_recent_error_logs", return_value="Err /home/alice/x"),
        patch.object(QMessageBox, "information"),
    ):
        dlg._copy_for_github()

    copied = QGuiApplication.clipboard().text()
    # User prose preserved verbatim; specs/logs sanitized
    assert "alice@example.com" in copied
    assert "/home/<user>/file" in copied

    dlg.txt_description.setPlainText("   ")
    with patch.object(QMessageBox, "warning") as mock_warn:
        dlg._submit_privately()
        mock_warn.assert_called_once()

    with patch.object(QMessageBox, "warning") as mock_warn:
        dlg._handle_submission_result(False, "offline")
        mock_warn.assert_called_once()
    dlg.close()


def test_scan_dialog_states_and_controls(qapp):
    dlg = ScanDialog(None, "Quick Scan", ["/tmp"], auto_start=False)
    dlg.on_status_changed("Running...")
    assert dlg.current_file_label.text() == "Running..."
    dlg.update_elapsed_time()
    assert "Elapsed:" in dlg.timer_label.text()

    with patch.object(dlg.scanner, "stop") as mock_stop:
        dlg.on_stop_clicked()
        mock_stop.assert_called_once()
        assert dlg.stop_btn.isEnabled() is False

    # Error report state
    err_rep = ScanReport("Quick Scan")
    err_rep.summary_text = "Error: Database missing"
    err_rep.errors_count = 1
    dlg.on_scan_completed(err_rep)
    assert "Failed" in dlg.title_label.text()

    # Cancelled report state
    cancel_rep = ScanReport("Quick Scan")
    cancel_rep.cancelled = True
    dlg.on_scan_completed(cancel_rep)
    assert "Cancelled" in dlg.title_label.text()
    dlg.close()


def test_update_dialog_completion_copy_toggle_and_cancel(qapp):
    dlg = ClamGlobalUpdateDialog(auto_start=False)
    dlg.on_line_emitted("Stage 1 output")
    dlg.on_copy_output()
    assert "Stage 1 output" in QGuiApplication.clipboard().text()

    dlg.on_toggle_console(False)
    assert dlg.txt_console.isVisible() is False
    dlg.on_toggle_console(True)
    assert dlg.txt_console.isHidden() is False

    dlg.on_pipeline_completed(True, "All good", code_updated=True)
    assert dlg.btn_restart.isHidden() is False
    assert dlg.btn_close.isEnabled() is True

    dlg.on_pipeline_completed(False, "FreshClam failed", code_updated=False)
    assert "Notices" in dlg.lbl_status.text()

    with patch.object(dlg.pipeline, "cancel") as mock_cancel:
        dlg.on_cancel_clicked()
        mock_cancel.assert_called_once()
    dlg.close()


# ---------------------------------------------------------------------------
# 5. MainWindow secondary interaction flows
# ---------------------------------------------------------------------------
def test_main_window_secondary_interactions(qapp):
    win = MainWindow()
    try:
        # Guest ID generator stays enabled across multiple clicks
        win.on_generate_guest_id_clicked()
        first = win.txt_user_id.text()
        assert win.btn_gen_guest.isEnabled() is True
        win.on_generate_guest_id_clicked()
        assert win.txt_user_id.text().startswith("Guest")
        assert first.startswith("Guest")

        # Reset watch folders restores Desktop & Downloads
        win.txt_watch_slot1.setText("/custom/1")
        win.txt_watch_slot2.setText("/custom/2")
        win.on_reset_watch_folders_clicked()
        assert win.txt_watch_slot1.text().endswith("Desktop")
        assert win.txt_watch_slot2.text().endswith("Downloads")

        # Telemetry master toggle enables/disables granular checkboxes
        win.on_telemetry_master_toggled(False)
        assert win.telem_sub_widget.isEnabled() is False
        win.on_telemetry_master_toggled(True)
        assert win.telem_sub_widget.isEnabled() is True

        # Empty selection in restore/delete shows info prompt cleanly
        win.quarantine_table.setCurrentCell(-1, -1)
        with patch.object(QMessageBox, "information") as mock_info:
            win.on_restore_selected()
            win.on_delete_selected()
            assert mock_info.call_count == 2

        # Memory scan with no readable targets notifies cleanly
        with (
            patch.object(win, "_ensure_engine_ready", return_value=True),
            patch.object(win.scanner, "get_running_process_targets", return_value=([], 5)),
            patch.object(QMessageBox, "information") as mock_info,
        ):
            win.on_memory_scan_clicked()
            mock_info.assert_called_once()

        # Daemon log & completion callbacks
        win.on_daemon_log("Loading DB into memory...")
        assert "Loading" in win.btn_daemon_action.text()
        with patch.object(QMessageBox, "information") as mock_info:
            win.on_daemon_activation_finished(True, "ClamD online")
            mock_info.assert_called_once()
        with patch.object(QMessageBox, "warning") as mock_warn:
            win.on_daemon_activation_finished(False, "Cancelled")
            mock_warn.assert_called_once()
    finally:
        win.close()
