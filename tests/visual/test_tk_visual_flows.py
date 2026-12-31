"""
Visual / rendered Tkinter Lite (tk_app.py) UI flow tests.

Intended to run on a real desktop VM or under Linux Xvfb with ffmpeg recording:
    PYEGCLAMUI_VISUAL=1 xvfb-run -a -s "-screen 0 1280x800x24" .venv/bin/pytest tests/visual/test_tk_visual_flows.py -v

Failed tests automatically retain an MP4 recording of the app window in
`tests/artifacts/videos/`. Passing tests delete their temporary recording.
"""

import pytest

from pyegclamui.gui.tk_app import TkinterApp, _tk_installed, tk
from tests.visual.conftest import get_tk_window_bbox, require_visual_display

pytestmark = pytest.mark.visual


@pytest.mark.parametrize("size", [(800, 600), (1024, 768)])
def test_tk_dashboard_tabs_and_live_stream_render(record_on_failure, size):
    """Renders Tkinter Lite at low-spec resolutions, switches tabs, and pumps scan events."""
    require_visual_display()
    if not _tk_installed or tk is None:
        pytest.skip("Tkinter is not installed in this Python environment.")

    width, height = size
    root = tk.Tk()
    try:
        root.geometry(f"{width}x{height}+0+0")
        app = TkinterApp(root)
        bbox = get_tk_window_bbox(root)
        record_on_failure(bbox=bbox, window_title=root.title())

        # Cycle through all 3 notebook tabs and verify no layout explosion
        for tab in (app.tab_scan, app.tab_quarantine, app.tab_maintenance):
            app.notebook.select(tab)
            root.update()
            assert root.winfo_width() <= width + 40
            assert root.winfo_height() <= height + 40

        # Feed simulated scan events into the live queue and pump UI
        app.notebook.select(app.tab_scan)
        app.is_scanning = True
        app.event_queue.put(("progress_file", "/tmp/sample_document.pdf"))
        app.event_queue.put(
            ("threat_found", {"path": "/tmp/eicar.com", "threat": "Eicar-Test", "action": "Quarantined"})
        )
        app._poll_event_queue()
        root.update()
        assert app.scanned_count >= 1
        assert app.threats_count >= 1
    finally:
        root.destroy()
