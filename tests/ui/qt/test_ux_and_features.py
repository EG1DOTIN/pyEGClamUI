"""
Regression tests for Phase 4 UX and functional enhancements.
"""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import psutil
from PySide6.QtWidgets import QApplication, QMessageBox

from pyegclamui.core.scanner import ClamScanner
from pyegclamui.gui.main_window import MainWindow
from pyegclamui.gui.setup_dialog import ClamSetupDialog
from pyegclamui.gui.styles import DARK_THEME_QSS, LIGHT_THEME_QSS, get_theme_qss
from pyegclamui.gui.update_dialog import ClamGlobalUpdateDialog


def test_theme_qss_selector():
    assert get_theme_qss("dark") is DARK_THEME_QSS
    assert get_theme_qss("light") is LIGHT_THEME_QSS
    assert get_theme_qss("LIGHT") is LIGHT_THEME_QSS
    assert get_theme_qss("unknown") is DARK_THEME_QSS
    assert "#f8fafc" in LIGHT_THEME_QSS


def test_scanner_running_process_targets(tmp_path):
    exe_a = tmp_path / "proc_a"
    exe_a.write_bytes(b"binary-a")
    exe_deleted = tmp_path / "proc_b (deleted)"

    fake_procs = [
        SimpleNamespace(info={"pid": 1, "exe": str(exe_a)}),
        SimpleNamespace(info={"pid": 2, "exe": str(exe_a)}),  # duplicate
        SimpleNamespace(info={"pid": 3, "exe": str(exe_deleted)}),  # deleted
        SimpleNamespace(info={"pid": 4, "exe": None}),  # inaccessible
    ]

    class _DeniedProc:
        @property
        def info(self):
            raise psutil.AccessDenied(pid=5)

    fake_procs.append(_DeniedProc())

    scanner = ClamScanner()
    with patch("psutil.process_iter", return_value=fake_procs):
        targets, skipped = scanner.get_running_process_targets()

    assert targets == [str(exe_a.resolve())]
    assert skipped == 3


def test_scanner_linux_mount_detection_includes_mnt_and_run_media():
    scanner = ClamScanner()
    fake_parts = [
        SimpleNamespace(mountpoint="/", fstype="ext4"),
        SimpleNamespace(mountpoint="/mnt/data", fstype="ext4"),
        SimpleNamespace(mountpoint="/run/media/user/usb", fstype="vfat"),
    ]
    with (
        patch("sys.platform", "linux"),
        patch("psutil.disk_partitions", return_value=fake_parts),
        patch.object(Path, "is_dir", return_value=True),
    ):
        drives = scanner.get_system_drives()
    assert "/" in drives
    assert "/mnt/data" in drives
    assert "/run/media/user/usb" in drives


def test_update_dialog_monotonic_stage3_progress(qapp):
    dlg = ClamGlobalUpdateDialog(auto_start=False)
    dlg.on_stage_changed(3, 4, "Updating Signatures")
    dlg.on_progress_changed(60, "")
    assert dlg.progress_bar.value() == 60

    # Stage 3 freshclam 10% should map inside 55..85 and never drop below 60
    dlg.on_progress_changed(10, "Downloading definitions: 8MiB/80MiB")
    assert dlg.progress_bar.value() >= 60

    dlg.on_progress_changed(100, "Downloading definitions: 80MiB/80MiB")
    assert dlg.progress_bar.value() == 85
    dlg.close()


def test_setup_dialog_verbose_toggle_no_unbounded_growth(qapp):
    dlg = ClamSetupDialog()
    base_h = dlg.height()
    dlg.on_verbose_toggled(True)
    assert dlg.height() == base_h + 120
    dlg.on_verbose_toggled(False)
    assert dlg.height() == base_h
    dlg.on_verbose_toggled(True)
    assert dlg.height() == base_h + 120
    dlg.close()


def test_main_window_theme_switcher_and_empty_vault(qapp):
    win = MainWindow()
    orig_theme = win.config.get("preferences", "theme", default="dark")
    try:
        assert hasattr(win, "cmb_theme")
        win.cmb_theme.setCurrentIndex(1)  # Light
        with patch.object(QMessageBox, "information") as mock_info:
            win.on_save_settings_clicked()
        assert win.config.get("preferences", "theme") == "light"
        assert QApplication.instance().styleSheet() == LIGHT_THEME_QSS

        with (
            patch.object(win.quarantine_mgr, "list_items", return_value=[]),
            patch.object(QMessageBox, "question") as mock_q,
            patch.object(QMessageBox, "information") as mock_info,
        ):
            win.on_empty_vault_clicked()
            mock_q.assert_not_called()
            mock_info.assert_called_once()
    finally:
        win.config.set("preferences", "theme", orig_theme)
        QApplication.instance().setStyleSheet(get_theme_qss(orig_theme))
        win.close()
