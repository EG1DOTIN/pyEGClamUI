"""
Regression tests for Phase 2 concurrency, performance, and data integrity.
"""

import json
import threading
from pathlib import Path
from unittest.mock import MagicMock, patch

from pyegclamui.core.config import Config
from pyegclamui.core.daemon import ClamDaemonClient
from pyegclamui.core.detector import ClamEngineDetector
from pyegclamui.core.monitor import DebouncedScanHandler
from pyegclamui.core.telemetry import TelemetryManager


def test_config_batch_writes_once(tmp_path):
    cfg = Config.__new__(Config)
    cfg.config_file = tmp_path / "config.json"
    cfg._lock = threading.RLock()
    cfg._defer_save = False
    cfg._dirty = False
    cfg.data = json.loads(json.dumps(Config.DEFAULT_CONFIG))

    save_calls = 0
    orig_replace = __import__("os").replace

    def counting_replace(src, dst):
        nonlocal save_calls
        save_calls += 1
        return orig_replace(src, dst)

    with patch("pyegclamui.core.config.os.replace", side_effect=counting_replace):
        with cfg.batch():
            for i in range(10):
                cfg.set("scan_settings", "max_file_size_mb", 10 + i)

    assert save_calls == 1
    assert cfg.get("scan_settings", "max_file_size_mb") == 19


def test_config_deep_merge_rejects_nondict_section():
    merged = Config._deep_merge(
        {"preferences": {"theme": "dark", "auto_updates": True}},
        {"preferences": "corrupted-string"},
    )
    assert isinstance(merged["preferences"], dict)
    assert merged["preferences"]["theme"] == "dark"


def test_detector_cache_shared_across_instances():
    d1 = ClamEngineDetector()
    d2 = ClamEngineDetector()
    d1.invalidate_cache()
    d1._cached_inspect = (9999999999.0, {"ready": True})
    assert d2._cached_inspect is not None
    assert d2._cached_inspect[1]["ready"] is True
    d2.invalidate_cache()
    assert d1._cached_inspect is None


def test_debounced_handler_bounds_pending_files():
    handler = DebouncedScanHandler(on_file_ready=lambda p: None, debounce_seconds=60.0)
    try:
        handler.MAX_PENDING_FILES = 10
        for i in range(25):
            handler._enqueue(f"/tmp/file_{i}.bin")
        assert len(handler.pending_files) == 10
    finally:
        handler.stop()


def test_no_qthread_terminate_in_src():
    root = Path(__file__).resolve().parent.parent / "src" / "pyegclamui"
    hits = [
        str(p)
        for p in root.rglob("*.py")
        if ".terminate()" in p.read_text(encoding="utf-8")
        and "worker.terminate()" in p.read_text(encoding="utf-8")
    ]
    assert hits == []


def test_daemon_scan_path_respects_cancel_event():
    client = ClamDaemonClient()
    mock_sock = MagicMock()
    mock_sock.__enter__.return_value = mock_sock
    cancel_event = threading.Event()

    def recv_side_effect(size):
        cancel_event.set()
        return b"/tmp/a: OK\n"

    mock_sock.recv.side_effect = recv_side_effect
    with patch.object(client, "_create_socket", return_value=mock_sock):
        res = client.scan_path("/tmp", cancel_event=cancel_event)
    assert len(res) == 1
    assert mock_sock.recv.call_count == 1


def test_telemetry_recent_error_logs_tail(tmp_path, monkeypatch):
    log_file = tmp_path / "2026-12-30-00-00-errors.log"
    log_file.write_text("\n".join(f"line {i}" for i in range(200)), encoding="utf-8")
    monkeypatch.setattr("pyegclamui.core.telemetry.AppPaths.get_logs_dir", staticmethod(lambda: tmp_path))
    mgr = TelemetryManager()
    tail = mgr.get_recent_error_logs(max_lines=5)
    assert "line 199" in tail
    assert "line 195" in tail
    assert "line 0\n" not in tail
