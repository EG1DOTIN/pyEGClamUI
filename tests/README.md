# pyEGClamUI Test Suite Guide (`tests/`)

This guide explains how the **pyEGClamUI** test suite is organized, how to run each layer (including visual tests on a VM), how failure-only `ffmpeg` MP4 recording works, and how to add new tests.

> [!NOTE]
> **Current Suite:** `324` collected tests (`315` non-visual + `9` visual).
> Non-visual baseline: 🟢 **`314 passed, 1 skipped`** (Windows-only registry test) in ~10s, 100% offline.

---

## 1. Folder Structure

```text
tests/
├── conftest.py                     # Shared QApplication fixture + retain-on-failure outcome hook
├── README.md                       # This guide
├── helpers/                        # Shared utilities (no test_* files)
│   ├── paths.py                    # Canonical REPO_ROOT, SRC_DIR, ARTIFACTS_DIR, VIDEOS_DIR
│   ├── mock_factories.py           # Isolated Config, fake socket/Popen, mocked ClamUpdater helpers
│   └── ffmpeg_recorder.py          # Cross-platform app-window MP4 recorder (retain-on-failure)
│
├── unit/                           # ⚡ Fast, isolated backend & packaging tests
│   ├── core/                       # config, daemon, detector, monitor, process, quarantine,
│   │                               # scanner, service_manager, setup_engine, system_capability,
│   │                               # telemetry, updater, security & perf regressions
│   ├── platform/                   # autostart (Win/Linux/macOS), desktop_integration, logging
│   └── packaging/                  # build.py, setup.py, setup edge cases, SemVer SSOT, ffmpeg helper
│
├── ui/                             # 🖥️ Headless widget & interaction tests (no visible screen needed)
│   ├── qt/                         # PySide6 MainWindow, dialogs, tray, icons, themes, dispatch
│   └── tk/                         # pyEGClamUI Lite (Tkinter) dashboard & queue event tests
│
├── integration/                    # 🔗 Multi-module offline end-to-end flows
│   ├── test_fake_clamd_socket.py   # Real local loopback TCP mock clamd server (full wire protocol)
│   ├── test_scan_to_quarantine_flow.py # Scan -> quarantine (0o600 + SHA-256) -> restore round-trip
│   ├── test_settings_to_scanner_flow.py # Config.batch() -> ClamScanner args & shared cache clear
│   └── test_cli_entrypoints.py     # Subprocess --help smoke checks for CLI entry points
│
├── visual/                         # 🎥 Real rendered display tests (VM or Linux Xvfb CI)
│   ├── conftest.py                 # record_on_failure fixture + Qt/Tk window bbox helpers
│   ├── test_qt_visual_flows.py     # Dark & Light tabs + all dialogs within screen bounds
│   └── test_tk_visual_flows.py     # Lite dashboard at 800x600 & 1024x768 + live queue stream
│
└── artifacts/videos/               # (gitignored) MP4 recordings saved ONLY when a visual test fails
```

---

## 2. Pytest Markers & Common Commands

Markers are declared in [`../pyproject.toml`](../pyproject.toml):

| Marker | Purpose | Requires Display? |
| :--- | :--- | :---: |
| `unit` | Fast isolated backend, platform, and packaging tests | ❌ No |
| `ui` | Headless Qt6 (`offscreen`) and Tkinter widget/callback tests | ❌ No |
| `integration` | Cross-module flows & real loopback TCP mock `clamd` | ❌ No |
| `visual` | Real rendered desktop window tests with `ffmpeg` retain-on-failure MP4 | 🟢 Yes (VM / `xvfb-run`) |
| `slow` | Tests spawning subprocesses or taking >1s | ❌ No |

### Running Tests Locally

```bash
# Run all non-visual tests (recommended everyday command)
.venv/bin/pytest tests/ -m "not visual" -q

# Live per-test names + print() output
.venv/bin/pytest tests/ -m "not visual" -s -vv

# Run a single layer
.venv/bin/pytest tests/unit/ -q
.venv/bin/pytest tests/ui/qt/ -v
.venv/bin/pytest tests/ui/tk/ -v
.venv/bin/pytest tests/integration/ -v

# Check the 10 slowest tests
.venv/bin/pytest tests/ -m "not visual" --durations=10

# Collect visual tests without executing them
.venv/bin/pytest tests/ -m visual --collect-only -q
```

### Running Visual Tests on a VM (or Linux CI)

```bash
# Headless Linux VM (virtual display + ffmpeg MP4 on failure)
PYEGCLAMUI_VISUAL=1 xvfb-run -a -s "-screen 0 1280x800x24" .venv/bin/pytest tests/visual/ -v

# Visible desktop VM (Windows / Linux / macOS)
PYEGCLAMUI_VISUAL=1 .venv/bin/pytest tests/visual/ -v
```

> [!TIP]
> On Windows, replace `.venv/bin/pytest` with `.venv\Scripts\pytest.exe`.
> On Linux, install `xvfb` and `ffmpeg` (`sudo apt install -y xvfb ffmpeg`) before running headless visual tests.

---

## 3. How Failure-Only MP4 Recording Works

```mermaid
flowchart LR
    A["Visual test starts"] --> B["Show Qt6 or Tkinter window"]
    B --> C["record_on_failure() starts ffmpeg<br/>(app-window bbox, 10 fps, yuv420p)"]
    C --> D["Test runs UI flows & assertions"]
    D --> E["Send 'q' to ffmpeg stdin<br/>(clean MP4 finalize)"]
    E --> F{"Test passed?"}
    F -- "🟢 Yes" --> G["Delete temp .mp4"]
    F -- "🔴 No" --> H["Keep tests/artifacts/videos/<test>.mp4"]
```

* **Graceful degradation:** If `ffmpeg` or a graphical display is unavailable, `WindowVideoRecorder.start()` returns `False` without breaking assertions.
* **Clean MP4 finalization:** Sending `b"q"` to `ffmpeg` stdin ensures playable H.264 `yuv420p` videos with `+faststart` metadata.
* **Zero Git clutter:** `tests/artifacts/` is in `.gitignore`. In [`.github/workflows/build.yml`](../.github/workflows/build.yml), failure videos are uploaded as a CI artifact **only when the Linux job fails**.

---

## 4. Writing New Tests (Checklist)

1. **Pick the right folder:** pure backend → `tests/unit/core/`, OS helpers → `tests/unit/platform/`, installers/build → `tests/unit/packaging/`, Qt6 UI → `tests/ui/qt/`, Tkinter Lite → `tests/ui/tk/`, multi-module → `tests/integration/`, rendered screen checks → `tests/visual/`.
2. **Never touch real user folders or live networks:** use `tmp_path`, `monkeypatch`, or helpers from [`helpers/mock_factories.py`](helpers/mock_factories.py) (e.g., `make_isolated_config(tmp_path)`).
3. **Never run real `git pull` or `freshclam`:** mock subprocess/socket calls (or use `mock_clamd_server` in [`integration/test_fake_clamd_socket.py`](integration/test_fake_clamd_socket.py)).
4. **Use canonical paths:** import `REPO_ROOT`, `SRC_DIR`, or `VIDEOS_DIR` from [`helpers/paths.py`](helpers/paths.py) instead of chaining `.parent.parent`.
5. **Document every module and test function:** include a concise docstring explaining *what* is verified and *why* it matters.
