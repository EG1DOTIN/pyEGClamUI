"""
Fixtures for @pytest.mark.visual tests with ffmpeg retain-on-failure app-window MP4 recording.

Usage on Linux VM / CI:
    PYEGCLAMUI_VISUAL=1 xvfb-run -a -s "-screen 0 1280x800x24" .venv/bin/pytest tests/visual/ -v
"""

from pathlib import Path
from typing import Optional, Tuple

import pytest

from tests.helpers.ffmpeg_recorder import (
    WindowVideoRecorder,
    has_graphical_display,
    sanitize_filename,
)
from tests.helpers.paths import VIDEOS_DIR


@pytest.fixture
def record_on_failure(request):
    """
    Provides a callable `start(bbox=None, window_title=None)` that begins recording
    the application window with ffmpeg. Automatically deletes the .mp4 if the test
    passes and keeps it under `tests/artifacts/videos/` ONLY if the test fails.
    """
    video_name = f"{sanitize_filename(request.node.nodeid)}.mp4"
    video_path: Path = VIDEOS_DIR / video_name
    recorder = WindowVideoRecorder(output_path=video_path, fps=10)

    def _start(
        bbox: Optional[Tuple[int, int, int, int]] = None,
        window_title: Optional[str] = None,
    ) -> bool:
        return recorder.start(bbox=bbox, window_title=window_title)

    yield _start

    failed = False
    for phase in ("rep_setup", "rep_call"):
        rep = getattr(request.node, phase, None)
        if rep is not None and rep.failed:
            failed = True
            break

    saved = recorder.stop(keep_file=failed)
    if saved is not None:
        print(f"\n[visual] Failure recording saved to: {saved}")


def get_qt_window_bbox(widget) -> Tuple[int, int, int, int]:
    """Returns (x, y, width, height) of a visible Qt top-level window."""
    geo = widget.frameGeometry()
    return geo.x(), geo.y(), max(2, geo.width()), max(2, geo.height())


def get_tk_window_bbox(root) -> Tuple[int, int, int, int]:
    """Returns (x, y, width, height) of a visible Tkinter root window."""
    root.update_idletasks()
    root.update()
    return (
        max(0, int(root.winfo_rootx())),
        max(0, int(root.winfo_rooty())),
        max(2, int(root.winfo_width())),
        max(2, int(root.winfo_height())),
    )


def require_visual_display():
    """Skips gracefully when invoked without a real or Xvfb graphical display."""
    if not has_graphical_display():
        pytest.skip(
            "Graphical display not available. Run on a VM or via: "
            'PYEGCLAMUI_VISUAL=1 xvfb-run -a -s "-screen 0 1280x800x24" pytest tests/visual/'
        )
