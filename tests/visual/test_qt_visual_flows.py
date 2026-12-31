"""
Visual / rendered Qt6 (PySide6) UI flow tests.

Intended to run on a real desktop VM or under Linux Xvfb with ffmpeg recording:
    PYEGCLAMUI_VISUAL=1 xvfb-run -a -s "-screen 0 1280x800x24" .venv/bin/pytest tests/visual/test_qt_visual_flows.py -v

Failed tests automatically retain an MP4 recording of the app window in
`tests/artifacts/videos/`. Passing tests delete their temporary recording.
"""

import pytest
from PySide6.QtWidgets import QApplication

from pyegclamui.gui.issue_dialog import IssueDialog
from pyegclamui.gui.main_window import MainWindow
from pyegclamui.gui.scan_dialog import ScanDialog
from pyegclamui.gui.setup_dialog import ClamSetupDialog
from pyegclamui.gui.styles import get_theme_qss
from pyegclamui.gui.update_dialog import ClamGlobalUpdateDialog
from pyegclamui.gui.welcome_dialog import WelcomeDialog
from tests.visual.conftest import get_qt_window_bbox, require_visual_display

pytestmark = pytest.mark.visual


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_main_window_all_tabs_render_without_overflow(qapp, record_on_failure, theme):
    """Cycles all 5 MainWindow tabs in Dark and Light themes asserting bounded geometry."""
    require_visual_display()
    app = QApplication.instance()
    orig_qss = app.styleSheet()
    win = MainWindow()
    try:
        app.setStyleSheet(get_theme_qss(theme))
        win.resize(920, 640)
        win.show()
        qapp.processEvents()
        record_on_failure(bbox=get_qt_window_bbox(win), window_title=win.windowTitle())

        for idx in range(win.tabs.count()):
            win.tabs.setCurrentIndex(idx)
            qapp.processEvents()
            assert win.width() <= 1280
            assert win.height() <= 900
            assert win.tabs.currentWidget() is not None
    finally:
        win.close()
        app.setStyleSheet(orig_qss)


@pytest.mark.parametrize(
    "dialog_factory",
    [
        lambda: ScanDialog(None, "Quick Scan", ["/tmp"], auto_start=False),
        lambda: ClamGlobalUpdateDialog(auto_start=False),
        lambda: ClamSetupDialog(),
        lambda: IssueDialog(),
        lambda: WelcomeDialog(),
    ],
)
def test_dialogs_render_cleanly_within_screen_bounds(qapp, record_on_failure, dialog_factory):
    """Opens each modal dialog and verifies its rendered size fits standard displays."""
    require_visual_display()
    dlg = dialog_factory()
    try:
        dlg.show()
        qapp.processEvents()
        record_on_failure(bbox=get_qt_window_bbox(dlg), window_title=dlg.windowTitle())

        assert dlg.width() > 200
        assert dlg.height() > 150
        assert dlg.width() <= 1280
        assert dlg.height() <= 900
    finally:
        dlg.close()
        qapp.processEvents()
