"""
Non-visual unit tests for the cross-platform ffmpeg app-window MP4 recorder helper.
"""

from unittest.mock import MagicMock, patch

import pytest

from tests.helpers.ffmpeg_recorder import (
    WindowVideoRecorder,
    build_ffmpeg_command,
    sanitize_filename,
)

pytestmark = pytest.mark.unit


def test_sanitize_filename():
    """Ensures pytest node IDs become safe, bounded MP4 filenames."""
    assert sanitize_filename("tests/visual/test_qt.py::test_tabs[dark]") == (
        "tests_visual_test_qt.py_test_tabs_dark"
    )
    assert sanitize_filename("   ") == "test"
    assert len(sanitize_filename("x" * 200)) == 120


def test_build_ffmpeg_command_linux_even_dimensions(monkeypatch, tmp_path):
    """Verifies Linux x11grab rounds odd window dimensions down to even yuv420p sizes."""
    monkeypatch.setenv("DISPLAY", ":99")
    with patch("sys.platform", "linux"):
        cmd = build_ffmpeg_command(tmp_path / "out.mp4", bbox=(10, 20, 801, 603), fps=12)
    assert "x11grab" in cmd
    assert "800x602" in cmd  # even dims for yuv420p
    assert ":99+10,20" in cmd
    assert "yuv420p" in cmd


def test_build_ffmpeg_command_windows_window_title(tmp_path):
    """Verifies Windows gdigrab targets the requested application window title."""
    with patch("sys.platform", "win32"):
        cmd = build_ffmpeg_command(tmp_path / "out.mp4", window_title="pyEGClamUI Lite")
    assert "gdigrab" in cmd
    assert "title=pyEGClamUI Lite" in cmd


def test_build_ffmpeg_command_macos_crop(tmp_path):
    """Verifies macOS avfoundation applies an even crop filter matching the window bbox."""
    with patch("sys.platform", "darwin"):
        cmd = build_ffmpeg_command(tmp_path / "out.mp4", bbox=(5, 6, 641, 481))
    assert "avfoundation" in cmd
    assert "crop=640:480:5:6" in cmd


def test_recorder_deletes_file_on_pass(tmp_path):
    """Ensures passing tests finalize ffmpeg cleanly via 'q' and delete the MP4 file."""
    out = tmp_path / "pass.mp4"
    out.write_bytes(b"fake-mp4")
    rec = WindowVideoRecorder(out)
    mock_proc = MagicMock()
    mock_proc.poll.return_value = None
    rec.process = mock_proc
    rec.is_recording = True

    res = rec.stop(keep_file=False)
    assert res is None
    assert not out.exists()
    mock_proc.stdin.write.assert_called_once_with(b"q")


def test_recorder_keeps_nonempty_file_on_failure(tmp_path):
    """Ensures failing tests finalize ffmpeg cleanly and retain non-empty MP4 output."""
    out = tmp_path / "fail.mp4"
    out.write_bytes(b"fake-mp4-data")
    rec = WindowVideoRecorder(out)
    mock_proc = MagicMock()
    mock_proc.poll.return_value = None
    rec.process = mock_proc
    rec.is_recording = True

    res = rec.stop(keep_file=True, tail_delay=0.0)
    assert res == out
    assert out.exists()
