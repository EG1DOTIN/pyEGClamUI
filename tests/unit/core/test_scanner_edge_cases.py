"""
Edge case tests for ClamScanner line parsing and process safety.
"""

from pyegclamui.core.scanner import ClamScanner, ScanReport


def test_parse_line_clean_file_windows():
    scanner = ClamScanner()
    line = r"C:\Users\John Doe\Documents\My Report.docx: OK"
    parsed = scanner.parse_line(line)

    assert parsed is not None
    assert parsed["type"] == "ok"
    assert parsed["path"] == r"C:\Users\John Doe\Documents\My Report.docx"
    assert not parsed["path"].endswith(":")


def test_parse_line_clean_file_unix():
    scanner = ClamScanner()
    line = "/var/log/custom:service:name.log: OK"
    parsed = scanner.parse_line(line)

    assert parsed is not None
    assert parsed["type"] == "ok"
    assert parsed["path"] == "/var/log/custom:service:name.log"


def test_parse_line_threat_detection():
    scanner = ClamScanner()
    line = r"C:\Downloads\malware_sample.exe: Win.Test.EICAR_HDB-1 FOUND"
    parsed = scanner.parse_line(line)

    assert parsed is not None
    assert parsed["type"] == "threat"
    assert parsed["path"] == r"C:\Downloads\malware_sample.exe"
    assert parsed["threat"] == "Win.Test.EICAR_HDB-1"


def test_parse_line_threat_with_colons():
    scanner = ClamScanner()
    line = r"C:\Folder:2\archive:part1.bin: Exploit.Payload FOUND"
    parsed = scanner.parse_line(line)

    assert parsed is not None
    assert parsed["type"] == "threat"
    assert parsed["path"] == r"C:\Folder:2\archive:part1.bin"
    assert parsed["threat"] == "Exploit.Payload"


def test_parse_line_error_message():
    scanner = ClamScanner()
    line = r"C:\Windows\System32\locked.sys: Can't open file or directory ERROR"
    parsed = scanner.parse_line(line)

    assert parsed is not None
    assert parsed["type"] == "error"
    assert parsed["path"] == r"C:\Windows\System32\locked.sys"
    assert "Can't open" in parsed["error"]


def test_parse_line_warning_message():
    scanner = ClamScanner()
    line = r"C:\Archive\huge.zip: Oversized.Zip WARNING"
    parsed = scanner.parse_line(line)

    assert parsed is not None
    assert parsed["type"] == "warning"
    assert parsed["path"] == r"C:\Archive\huge.zip"
    assert parsed["warning"] == "Oversized.Zip"


def test_parse_line_summary_metrics():
    scanner = ClamScanner()
    assert scanner.parse_line("Scanned files: 250") == {"type": "summary_scanned_files", "count": 250}
    assert scanner.parse_line("Infected files: 5") == {"type": "summary_infected_files", "count": 5}
    assert scanner.parse_line("Total errors: 3") == {"type": "summary_errors", "count": 3}


def test_parse_line_empty_and_whitespace():
    scanner = ClamScanner()
    assert scanner.parse_line("") is None
    assert scanner.parse_line("    \n  ") is None


def test_scan_empty_targets():
    scanner = ClamScanner()
    report = scanner.scan(scan_type="Custom Scan", targets=[])
    assert not report.cancelled
    assert "No target paths" in report.summary_text


def test_build_clamscan_args_no_duplicate_max_filesize(monkeypatch):
    scanner = ClamScanner()
    monkeypatch.setattr(scanner.detector, "get_clamscan_path", lambda: "/usr/bin/clamscan")
    args = scanner.build_clamscan_args(["/tmp/target"])
    filesize_flags = [a for a in args if a.startswith("--max-filesize=")]
    assert len(filesize_flags) == 1


def test_scan_clamdscan_oserror_falls_back_to_clamscan(monkeypatch):
    from unittest.mock import MagicMock

    scanner = ClamScanner()
    monkeypatch.setattr(scanner.detector, "check_daemon_socket", lambda: (True, "TCP (127.0.0.1:3310)"))
    monkeypatch.setattr(scanner.detector, "get_clamdscan_path", lambda: "C:/ClamAV/clamdscan.exe")
    monkeypatch.setattr(scanner.detector, "get_clamscan_path", lambda: "C:/ClamAV/clamscan.exe")
    monkeypatch.setattr("pyegclamui.core.scanner.log_scan_report", lambda **kw: None)

    call_cmds = []

    def fake_spawn(cmd, **kwargs):
        call_cmds.append(cmd[0])
        if "clamdscan" in cmd[0]:
            err = OSError("Incompatible")
            err.winerror = 216
            raise err
        proc = MagicMock()
        proc.stdout.readline.side_effect = ["/tmp/clean.txt: OK\n", "Scanned files: 1\n", ""]
        proc.returncode = 0
        return proc

    monkeypatch.setattr("pyegclamui.core.scanner.spawn_hidden_process", fake_spawn)

    report = scanner.scan(scan_type="Quick Scan", targets=["/tmp/clean.txt"], prefer_daemon=True)
    assert len(call_cmds) == 2
    assert report.scanned_files == 1
    assert report.errors_count == 0


def test_scan_exit_2_partial_warning_with_scanned_files(monkeypatch):
    """Exit code 2 after scanning accessible files reports a partial warning, not fatal error."""
    from unittest.mock import MagicMock

    scanner = ClamScanner()
    monkeypatch.setattr(scanner.detector, "check_daemon_socket", lambda: (False, "Offline"))
    monkeypatch.setattr(scanner.detector, "get_clamscan_path", lambda: "/usr/bin/clamscan")
    monkeypatch.setattr("pyegclamui.core.scanner.log_scan_report", lambda **kw: None)

    proc = MagicMock()
    proc.stdout.readline.side_effect = [
        "/home/user/ok.txt: OK\n",
        "WARNING: Can't open directory /tmp/secret\n",
        "Scanned files: 1\n",
        "",
    ]
    proc.returncode = 2
    monkeypatch.setattr("pyegclamui.core.scanner.spawn_hidden_process", lambda *a, **kw: proc)

    report = scanner.scan(scan_type="Quick Scan", targets=["/tmp"], prefer_daemon=False)
    assert report.scanned_files == 1
    assert report.threats_found == 0
    assert report.errors_count >= 1
    assert report.summary_text.startswith("Warning:")
    assert not report.summary_text.startswith("Error:")
    assert "Can't open directory /tmp/secret" in report.summary_text
    assert any("Can't open directory /tmp/secret" in e.get("error", "") for e in report.errors_list)


def test_scan_exit_2_fatal_when_zero_files_scanned(monkeypatch):
    """Exit code 2 with zero scanned files remains a fatal engine error."""
    from unittest.mock import MagicMock

    scanner = ClamScanner()
    monkeypatch.setattr(scanner.detector, "check_daemon_socket", lambda: (False, "Offline"))
    monkeypatch.setattr(scanner.detector, "get_clamscan_path", lambda: "/usr/bin/clamscan")
    monkeypatch.setattr("pyegclamui.core.scanner.log_scan_report", lambda **kw: None)

    proc = MagicMock()
    proc.stdout.readline.side_effect = [
        "LibClamAV Error: No supported database files found\n",
        "Scanned files: 0\n",
        "",
    ]
    proc.returncode = 2
    monkeypatch.setattr("pyegclamui.core.scanner.spawn_hidden_process", lambda *a, **kw: proc)

    report = scanner.scan(scan_type="Quick Scan", targets=["/tmp"], prefer_daemon=False)
    assert report.scanned_files == 0
    assert report.summary_text.startswith("Error:")
    assert "No supported database files found" in report.summary_text


def test_scan_exit_2_fatal_on_libclamav_error_even_with_scanned_files(monkeypatch):
    """LibClamAV Error keeps exit code 2 fatal even if some files were already scanned."""
    from unittest.mock import MagicMock

    scanner = ClamScanner()
    monkeypatch.setattr(scanner.detector, "check_daemon_socket", lambda: (False, "Offline"))
    monkeypatch.setattr(scanner.detector, "get_clamscan_path", lambda: "/usr/bin/clamscan")
    monkeypatch.setattr("pyegclamui.core.scanner.log_scan_report", lambda **kw: None)

    proc = MagicMock()
    proc.stdout.readline.side_effect = [
        "/home/user/ok.txt: OK\n",
        "LibClamAV Error: Database corrupted\n",
        "Scanned files: 1\n",
        "",
    ]
    proc.returncode = 2
    monkeypatch.setattr("pyegclamui.core.scanner.spawn_hidden_process", lambda *a, **kw: proc)

    report = scanner.scan(scan_type="Quick Scan", targets=["/tmp"], prefer_daemon=False)
    assert report.scanned_files == 1
    assert report.summary_text.startswith("Error:")
    assert "Database corrupted" in report.summary_text


def test_scan_exit_2_partial_warning_captures_permission_denied(monkeypatch):
    """Raw Permission denied lines are preserved in partial warning summaries."""
    from unittest.mock import MagicMock

    scanner = ClamScanner()
    monkeypatch.setattr(scanner.detector, "check_daemon_socket", lambda: (False, "Offline"))
    monkeypatch.setattr(scanner.detector, "get_clamscan_path", lambda: "/usr/bin/clamscan")
    monkeypatch.setattr("pyegclamui.core.scanner.log_scan_report", lambda **kw: None)

    proc = MagicMock()
    proc.stdout.readline.side_effect = [
        "/home/user/ok.txt: OK\n",
        "/tmp/root_only.sock: Permission denied\n",
        "Scanned files: 1\n",
        "",
    ]
    proc.returncode = 2
    monkeypatch.setattr("pyegclamui.core.scanner.spawn_hidden_process", lambda *a, **kw: proc)

    report = scanner.scan(scan_type="Quick Scan", targets=["/tmp"], prefer_daemon=False)
    assert report.summary_text.startswith("Warning:")
    assert "Permission denied" in report.summary_text
    assert any("Permission denied" in e.get("error", "") for e in report.errors_list)


def test_scan_exit_2_partial_warning_cross_platform_phrases(monkeypatch):
    """Windows/macOS unreadable file messages are captured as partial warnings."""
    from unittest.mock import MagicMock

    for sample_line in (
        "C:\\pagefile.sys: Access is denied",
        "C:\\locked.bin: Access denied",
        "/Users/alice/Documents/file.txt: Operation not permitted",
        "/private/var/folders/x: Can't stat",
    ):
        scanner = ClamScanner()
        monkeypatch.setattr(scanner.detector, "check_daemon_socket", lambda: (False, "Offline"))
        monkeypatch.setattr(scanner.detector, "get_clamscan_path", lambda: "/usr/bin/clamscan")
        monkeypatch.setattr("pyegclamui.core.scanner.log_scan_report", lambda **kw: None)

        proc = MagicMock()
        proc.stdout.readline.side_effect = [
            "/ok.txt: OK\n",
            f"{sample_line}\n",
            "Scanned files: 1\n",
            "",
        ]
        proc.returncode = 2
        monkeypatch.setattr("pyegclamui.core.scanner.spawn_hidden_process", lambda *a, **kw: proc)

        report = scanner.scan(scan_type="Quick Scan", targets=["/target"], prefer_daemon=False)
        assert report.summary_text.startswith("Warning:"), f"Failed for {sample_line}"
        assert sample_line in report.summary_text


def test_get_quick_scan_paths_windows_ignores_empty_env_vars(monkeypatch):
    """Empty TEMP/APPDATA env vars must not resolve to the current working directory."""
    from pathlib import Path

    scanner = ClamScanner()
    cwd_resolved = str(Path.cwd().resolve())
    monkeypatch.setattr("sys.platform", "win32")
    monkeypatch.setenv("TEMP", "")
    monkeypatch.setenv("APPDATA", "")

    paths = scanner.get_quick_scan_paths()
    assert cwd_resolved not in paths


def test_scan_exit_2_preserves_fatal_error_over_later_warning(monkeypatch):
    """A later warning line must not overwrite an earlier fatal LibClamAV Error."""
    from unittest.mock import MagicMock

    scanner = ClamScanner()
    monkeypatch.setattr(scanner.detector, "check_daemon_socket", lambda: (False, "Offline"))
    monkeypatch.setattr(scanner.detector, "get_clamscan_path", lambda: "/usr/bin/clamscan")
    monkeypatch.setattr("pyegclamui.core.scanner.log_scan_report", lambda **kw: None)

    proc = MagicMock()
    proc.stdout.readline.side_effect = [
        "/ok.txt: OK\n",
        "LibClamAV Error: Database corrupted\n",
        "WARNING: Can't open /tmp/secret\n",
        "Scanned files: 1\n",
        "",
    ]
    proc.returncode = 2
    monkeypatch.setattr("pyegclamui.core.scanner.spawn_hidden_process", lambda *a, **kw: proc)

    report = scanner.scan(scan_type="Quick Scan", targets=["/tmp"], prefer_daemon=False)
    assert report.summary_text.startswith("Error:")
    assert "Database corrupted" in report.summary_text
    assert "Can't open /tmp/secret" not in report.summary_text


def test_scan_exit_2_case_insensitive_permission_phrase(monkeypatch):
    """Lowercase 'permission denied' / 'access is denied' lines are captured."""
    from unittest.mock import MagicMock

    scanner = ClamScanner()
    monkeypatch.setattr(scanner.detector, "check_daemon_socket", lambda: (False, "Offline"))
    monkeypatch.setattr(scanner.detector, "get_clamscan_path", lambda: "/usr/bin/clamscan")
    monkeypatch.setattr("pyegclamui.core.scanner.log_scan_report", lambda **kw: None)

    proc = MagicMock()
    proc.stdout.readline.side_effect = [
        "/ok.txt: OK\n",
        "/tmp/locked: permission denied\n",
        "Scanned files: 1\n",
        "",
    ]
    proc.returncode = 2
    monkeypatch.setattr("pyegclamui.core.scanner.spawn_hidden_process", lambda *a, **kw: proc)

    report = scanner.scan(scan_type="Quick Scan", targets=["/tmp"], prefer_daemon=False)
    assert report.summary_text.startswith("Warning:")
    assert "permission denied" in report.summary_text
