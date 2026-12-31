"""
Subprocess smoke tests for pyEGClamUI CLI entry points.
"""

import subprocess
import sys

import pytest

pytestmark = pytest.mark.integration


def test_scanner_cli_help():
    """Verifies `python -m pyegclamui.core.scanner --help` exits 0 with scan flags."""
    res = subprocess.run(
        [sys.executable, "-m", "pyegclamui.core.scanner", "--help"],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert res.returncode == 0
    assert "--memory" in res.stdout
    assert "--quick" in res.stdout
    assert "--full" in res.stdout


def test_setup_cli_help():
    """Verifies `python -m pyegclamui.core.setup_engine --help` exits 0 with setup flags."""
    res = subprocess.run(
        [sys.executable, "-m", "pyegclamui.core.setup_engine", "--help"],
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert res.returncode == 0
    assert "--check" in res.stdout
    assert "--install" in res.stdout
