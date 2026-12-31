"""Canonical path resolution helpers shared across all nested test folders."""

from pathlib import Path

TESTS_DIR: Path = Path(__file__).resolve().parent.parent
REPO_ROOT: Path = TESTS_DIR.parent
SRC_DIR: Path = REPO_ROOT / "src" / "pyegclamui"
ARTIFACTS_DIR: Path = TESTS_DIR / "artifacts"
VIDEOS_DIR: Path = ARTIFACTS_DIR / "videos"
