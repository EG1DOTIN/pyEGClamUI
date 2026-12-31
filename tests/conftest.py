"""
Centric pytest configuration and shared fixtures for pyEGClamUI test suite.
Ensures headless Qt QPA initialization across Windows, Linux, and macOS,
and records per-test outcome flags for ffmpeg retain-on-failure video hooks.
"""

import os

import pytest

# Default to offscreen only when no explicit visual run is requested
if "PYEGCLAMUI_VISUAL" not in os.environ:
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication


def pytest_runtest_makereport(item, call):
    """Stores phase outcomes on item so retain-on-failure fixtures know if a test failed."""
    outcome = yield
    rep = outcome.get_result()
    setattr(item, f"rep_{rep.when}", rep)


pytest_runtest_makereport = pytest.hookimpl(hookwrapper=True, tryfirst=True)(
    pytest_runtest_makereport
)


@pytest.fixture(scope="session")
def qapp():
    """Shared single QApplication session fixture with clean teardown."""
    app = QApplication.instance()
    if app is None:
        app = QApplication(["pyEGClamUI-Test"])
    yield app
