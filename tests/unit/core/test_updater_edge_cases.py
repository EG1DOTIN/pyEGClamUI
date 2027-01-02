"""
Edge case tests for ClamUpdater database freshness and execution safety.
"""

from pyegclamui.core.updater import ClamUpdater


def test_updater_missing_freshclam():
    updater = ClamUpdater()
    # Force detector to return None for freshclam
    updater.detector.find_executable = lambda *args, **kwargs: None

    success, msg = updater.run_update()
    assert not success
    assert "freshclam executable not found" in msg


def test_updater_is_database_recent_not_installed():
    updater = ClamUpdater()
    updater.detector.get_engine_version = lambda: {
        "installed": False,
        "clamav_version": "Not Found",
        "db_date": "Unknown"
    }
    is_recent, msg = updater.is_database_recent()
    assert not is_recent
    assert "not installed" in msg


def test_updater_is_database_recent_outdated():
    updater = ClamUpdater()
    updater.detector.get_engine_version = lambda: {
        "installed": True,
        "clamav_version": "ClamAV 1.4.0",
        "db_version": "27000",
        "db_date": "Jan 01 2020",
    }
    is_recent, msg = updater.is_database_recent(max_days=7)
    assert not is_recent
    assert "Outdated" in msg


def test_updater_is_database_recent_missing_signatures():
    """'Run FreshClam' sentinel reports missing signatures instead of parse failure."""
    updater = ClamUpdater()
    updater.detector.get_engine_version = lambda: {
        "installed": True,
        "clamav_version": "ClamAV 0.103.8",
        "db_version": "Missing (Update Required)",
        "db_date": "Run FreshClam",
        "has_signatures": False,
    }
    is_recent, msg = updater.is_database_recent()
    assert not is_recent
    assert "No signatures found" in msg
    assert "Unable to parse" not in msg


def test_updater_apparmor_fallback_via_pkexec_succeeds(tmp_path):
    """Ubuntu AppArmor block on user freshclam.conf retries with pkexec system config."""
    from pathlib import Path
    from unittest.mock import patch

    updater = ClamUpdater()
    updater.detector.get_freshclam_path = lambda: "/usr/bin/freshclam"
    updater.detector.invalidate_cache = lambda: None
    updater.config.set = lambda *a, **kw: None

    calls = []

    def fake_exec(cmd, on_line=None):
        calls.append(cmd)
        if cmd[0] == "/usr/bin/pkexec":
            return 0, ["Database updated successfully"]
        return 2, [f"ERROR: Can't open/parse the config file {tmp_path}/freshclam.conf"]

    orig_is_file = Path.is_file

    def fake_is_file(self):
        if str(self) == "/etc/clamav/freshclam.conf":
            return True
        return orig_is_file(self)

    with (
        patch("pyegclamui.core.updater.AppPaths.get_config_dir", return_value=tmp_path),
        patch("pyegclamui.core.updater.AppPaths.get_database_dir", return_value=tmp_path / "db"),
        patch("sys.platform", "linux"),
        patch("shutil.which", return_value="/usr/bin/pkexec"),
        patch.object(Path, "is_file", fake_is_file),
        patch.object(updater, "_execute_freshclam", side_effect=fake_exec),
    ):
        ok, msg = updater.run_update()

    assert ok is True
    assert "updated successfully" in msg.lower()
    assert len(calls) == 2
    assert calls[1] == ["/usr/bin/pkexec", "/usr/bin/freshclam", "--stdout"]


def test_updater_apparmor_pkexec_cancel_returns_clear_message(tmp_path):
    """Declining pkexec prompt reports cancellation cleanly."""
    from pathlib import Path
    from unittest.mock import patch

    updater = ClamUpdater()
    updater.detector.get_freshclam_path = lambda: "/usr/bin/freshclam"

    def fake_exec(cmd, on_line=None):
        if cmd[0] == "/usr/bin/pkexec":
            return 126, []
        return 2, [f"ERROR: Can't open/parse the config file {tmp_path}/freshclam.conf"]

    orig_is_file = Path.is_file

    def fake_is_file(self):
        if str(self) == "/etc/clamav/freshclam.conf":
            return True
        return orig_is_file(self)

    with (
        patch("pyegclamui.core.updater.AppPaths.get_config_dir", return_value=tmp_path),
        patch("pyegclamui.core.updater.AppPaths.get_database_dir", return_value=tmp_path / "db"),
        patch("sys.platform", "linux"),
        patch("shutil.which", return_value="/usr/bin/pkexec"),
        patch.object(Path, "is_file", fake_is_file),
        patch.object(updater, "_execute_freshclam", side_effect=fake_exec),
    ):
        ok, msg = updater.run_update()

    assert ok is False
    assert "cancelled" in msg.lower()


def test_updater_format_failure_lock_and_specific_error():
    """Failure formatter distinguishes daemon lock, non-network errors, and network errors."""
    lock_msg = ClamUpdater._format_update_failure(
        2, ["ERROR: /var/log/clamav/freshclam.log is locked by another process"]
    )
    assert "clamav-freshclam" in lock_msg
    assert "internet" not in lock_msg.lower()

    cfg_msg = ClamUpdater._format_update_failure(
        2, ["ERROR: Can't open/parse the config file /tmp/freshclam.conf"]
    )
    assert "Can't open/parse" in cfg_msg
    assert "internet" not in cfg_msg.lower()

    net_msg = ClamUpdater._format_update_failure(
        2, ["ERROR: Can't download main.cvd from database.clamav.net"]
    )
    assert "internet connectivity" in net_msg.lower()


def test_updater_detects_running_freshclam_cross_platform():
    """When freshclam is running, status reports updating and run_update short-circuits."""
    from types import SimpleNamespace
    from unittest.mock import patch

    updater = ClamUpdater()
    updater.detector.get_freshclam_path = lambda: "/usr/bin/freshclam"
    updater.detector.get_engine_version = lambda: {
        "installed": True,
        "clamav_version": "ClamAV 0.103.8",
        "db_version": "Missing (Update Required)",
        "db_date": "Run FreshClam",
        "has_signatures": False,
    }
    fake_proc = SimpleNamespace(info={"pid": 99999, "name": "freshclam", "cmdline": ["/usr/bin/freshclam", "--stdout"]})
    with patch("psutil.process_iter", return_value=[fake_proc]):
        running, reason = ClamUpdater.is_update_in_progress()
        assert running is True
        assert "freshclam" in reason

        is_recent, msg = updater.is_database_recent()
        assert is_recent is False
        assert "Updating in background" in msg
        assert "Missing" not in msg

        ok, run_msg = updater.run_update()
        assert ok is False
        assert "already running" in run_msg.lower()


def test_updater_read_recent_freshclam_log(tmp_path):
    """Tail reader returns the last N non-empty lines and handles missing files."""
    from unittest.mock import patch

    log_file = tmp_path / "freshclam.log"
    log_file.write_text("\n".join(f"line {i}" for i in range(10)) + "\n\n", encoding="utf-8")

    with patch.object(ClamUpdater, "get_freshclam_log_candidates", return_value=[log_file]):
        path, lines = ClamUpdater.read_recent_freshclam_log(max_lines=3)
    assert path == log_file
    assert lines == ["line 7", "line 8", "line 9"]

    with patch.object(
        ClamUpdater, "get_freshclam_log_candidates", return_value=[tmp_path / "missing.log"]
    ):
        path, lines = ClamUpdater.read_recent_freshclam_log()
    assert path is None
    assert lines == []


def test_updater_ignores_sleeping_freshclam_daemon():
    """Resident `freshclam -d` daemon must not lock the UI in 'Updating...' state."""
    from types import SimpleNamespace
    from unittest.mock import patch

    daemon_proc = SimpleNamespace(
        info={"pid": 12345, "name": "freshclam", "cmdline": ["/usr/bin/freshclam", "-d", "--foreground=true"]}
    )
    with patch("psutil.process_iter", return_value=[daemon_proc]):
        running, _ = ClamUpdater.is_update_in_progress()
        assert running is False
        assert ClamUpdater.has_freshclam_daemon() is True


def test_updater_get_freshclam_cooldown():
    """Detects active future cool-down timestamps and ignores expired ones."""
    from datetime import datetime, timedelta
    from unittest.mock import patch

    future_ts = (datetime.now() + timedelta(hours=3)).strftime("%Y-%m-%d %H:%M:%S")
    past_ts = (datetime.now() - timedelta(hours=3)).strftime("%Y-%m-%d %H:%M:%S")

    with patch.object(
        ClamUpdater,
        "read_recent_freshclam_log",
        return_value=(None, [f"WARNING: You are still on cool-down until after: {future_ts}"]),
    ):
        assert ClamUpdater.get_freshclam_cooldown() == future_ts

    with patch.object(
        ClamUpdater,
        "read_recent_freshclam_log",
        return_value=(None, [f"WARNING: You are still on cool-down until after: {past_ts}"]),
    ):
        assert ClamUpdater.get_freshclam_cooldown() is None


def test_updater_stop_external_update():
    """Terminates active non-daemon freshclam and ignores sleeping daemons."""
    from unittest.mock import MagicMock, patch

    daemon_proc = MagicMock()
    daemon_proc.info = {"pid": 100, "name": "freshclam", "cmdline": ["/usr/bin/freshclam", "-d"]}
    active_proc = MagicMock()
    active_proc.info = {"pid": 200, "name": "freshclam", "cmdline": ["/usr/bin/freshclam", "--stdout"]}

    with patch("psutil.process_iter", return_value=[daemon_proc, active_proc]):
        ok, msg = ClamUpdater.stop_external_update()

    assert ok is True
    assert "1" in msg
    active_proc.terminate.assert_called_once()
    daemon_proc.terminate.assert_not_called()
