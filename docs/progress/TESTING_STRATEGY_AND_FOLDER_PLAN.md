# Full Testing Strategy & `tests/` Reorganization Plan (Visual + Non-Visual)

> [!IMPORTANT]
> **Status:** Implemented (visual tests NOT executed locally — ready to run on your VM via `xvfb-run` or native desktop).
> Non-visual suite (`-m "not visual"`): verified passing with zero lost tests across `tests/unit/`, `tests/ui/`, and `tests/integration/`.

---

## 1. Goals & Design Principles

Today, **pyEGClamUI** has **32 flat test files** inside `tests/` (`302 passed, 1 skipped` in ~9s). Every test is helpful, but keeping unit tests, edge-case tests, Qt6 widget tests, Tkinter Lite tests, installer tests, and future visual/video tests in one flat folder makes it hard to find things or run only the layer you care about.

This plan organizes **all testing inside `tests/` only** using clear sub-folders and pytest markers, adding:

* **Complete non-visual coverage** (unit, edge-case, integration, security, concurrency, packaging/CLI).
* **Qt6 (`PySide6`) interaction & visual testing** using `pytest-qt` + offscreen/Xvfb widget rendering.
* **Tkinter Lite (`tk_app.py`) interaction & layout testing** using real `tk.Tk()` + `root.update()` + geometry checks inside Xvfb.
* **Failure-only app-window MP4 recording** using `ffmpeg` (`retain-on-failure`), deleting recordings automatically when tests pass and saving playable `.mp4` videos only when a test fails.
* **Zero runtime bloat**: test tools stay strictly in `[project.optional-dependencies]` (`dev` / `visual`) and never ship in the app.

### Local Environment Snapshot

| Tool / Requirement | Current Status | Notes |
| :--- | :---: | :--- |
| `pytest` (`.venv/bin/pytest`) | 🟢 Installed | Currently `302 passed, 1 skipped` in `9.13s` |
| `ffmpeg` (`/usr/bin/ffmpeg`) | 🟢 Installed | Ready for local `x11grab` / `gdigrab` MP4 recording |
| `xvfb-run` | ⚪ Not installed | Needed only for headless Linux visual/video runs (`sudo apt install xvfb`) |
| `pytest-qt` | ⚪ Optional | Recommended for Qt6 `qtbot` clicks/typing/signal waits |
| `pytest-cov` | ⚪ Optional | Recommended for line/branch coverage reports |
| GitHub Actions CI | 🟢 Active | [`.github/workflows/build.yml`](../../.github/workflows/build.yml) runs on Windows, Linux, and macOS |

---

## 2. Target `tests/` Folder Structure

Everything stays inside **`tests/`** — grouped by **test layer** and **subsystem**, with zero duplicate naming and a single shared `conftest.py` plus lightweight fixtures per sub-folder.

```text
tests/
├── conftest.py                         # Shared QApplication, tmp isolation, ffmpeg retain-on-failure hook
├── helpers/                            # Reusable test helpers (mocks, fake clamd, window-bbox grabber)
│   ├── __init__.py
│   ├── ffmpeg_recorder.py              # Cross-platform app-window MP4 recorder (Linux/Win/macOS)
│   └── mock_factories.py               # Shared fake Popen, socket, psutil, and config builders
│
├── unit/                               # ⚡ Fast, pure backend unit & edge-case tests (<3s, no GUI)
│   ├── core/
│   │   ├── test_config.py              # Config load/save/defaults/batch/RLock/AppPaths
│   │   ├── test_config_edge_cases.py   # Corrupted JSON, root array, scalar intermediates, threads
│   │   ├── test_daemon.py              # clamd socket protocol, framing, latency ping
│   │   ├── test_daemon_edge_cases.py   # Control chars (\r\n\0), fragmented chunks, colon-in-path
│   │   ├── test_detector.py            # Binary discovery, caching, WinError 216, DB dirs
│   │   ├── test_monitor.py             # Debouncing, temp-file filter, on_moved, ThreadPool bounds
│   │   ├── test_process.py             # Hidden subprocess kwargs, PE header checks
│   │   ├── test_quarantine.py          # Quarantine/restore/delete/clear, QuarantineItem round-trip
│   │   ├── test_quarantine_edge_cases.py # Symlinks, traversal, 0o600 perms, metadata rollback
│   │   ├── test_scanner.py             # Profiles, args, memory scan, daemon scan, duration
│   │   ├── test_scanner_edge_cases.py  # Exit codes 0/1/2, Trash no-fallback, invalid max_filesize
│   │   ├── test_service_manager.py     # Status, single-ping latency, Win32 timeout, pkexec 126
│   │   ├── test_setup_engine.py        # freshclam.conf init, PATH register, MSI magic/SHA/Authenticode
│   │   ├── test_system_capability.py   # RAM/bit-width limits & GUI tier qualification
│   │   ├── test_telemetry.py           # Consent, Firestore conversion, ID validation, heartbeat
│   │   ├── test_telemetry_edge_cases.py # Sanitization (paths/email/IP/generic words), tail deque
│   │   ├── test_updater.py             # freshclam exit codes, DB age, GlobalUpdatePipeline
│   │   └── test_updater_edge_cases.py  # Frozen/non-venv skip, GIT_TERMINAL_PROMPT=0, unparseable date
│   ├── platform/
│   │   ├── test_autostart.py           # Windows Registry, Linux XDG, macOS plistlib escaping
│   │   ├── test_desktop_integration.py # .desktop entry generation, install/uninstall in tmp
│   │   └── test_logging.py             # TimestampedFileHandler rotation, byte counter, open_log_folder
│   └── packaging/
│       ├── test_build_script.py        # Platform packaging metadata & archive specs
│       ├── test_setup_script.py        # setup/setup.py installer, venv, shortcuts, mocked global updater
│       ├── test_setup_edge_cases.py    # 32-bit detection, missing Qt libs, low-spec fallback
│       └── test_version.py             # SemVer & SSOT sync (__init__.py, pyproject.toml, .iss)
│
├── ui/                                 # 🖥️ Non-visual widget & interaction tests (headless/offscreen)
│   ├── qt/
│   │   ├── conftest.py                 # Qt fixtures (qtbot / isolated MainWindow factory)
│   │   ├── test_app_dispatch.py        # CLI flags, dual-tier dispatch, crash handler, single-instance
│   │   ├── test_main_window.py         # Tabs, status matrix, settings save/reload, theme switcher
│   │   ├── test_dialogs.py             # ScanDialog, UpdateDialog, SetupDialog, WelcomeDialog, IssueDialog
│   │   ├── test_tray.py                # SystemTrayManager menu, tooltip, trigger, notifications
│   │   ├── test_icons_and_theme.py     # All 19 IconFactory icons, DARK/LIGHT QSS, platform_theme
│   │   └── test_monitored_folders.py   # Strict 2-folder cap & watch directory updates
│   └── tk/
│       ├── conftest.py                 # Tkinter Lite fixtures (stubbed + real Tk helpers)
│       ├── test_tk_app.py              # Mocked/headless unit tests (current 21+ tests)
│       └── test_tk_interactions.py     # Real tk.Tk() button.invoke(), notebook switch, queue events
│
├── integration/                        # 🔗 Cross-module end-to-end flows (no live network)
│   ├── test_scan_to_quarantine_flow.py # Fake ClamAV threat -> ScanDialog/Scanner -> Vault -> Restore
│   ├── test_settings_to_scanner_flow.py # Settings batch save -> Config -> Scanner args & Detector cache
│   ├── test_cli_entrypoints.py         # pyegclamui-scan (--memory/--quick) & pyegclamui-setup --check
│   └── test_fake_clamd_socket.py       # Real local Unix/TCP loopback mock clamd server (full protocol)
│
├── visual/                             # 🎥 Real rendered display tests + ffmpeg retain-on-failure MP4
│   ├── conftest.py                     # @pytest.mark.visual setup, Xvfb guard, record_on_failure fixture
│   ├── test_qt_visual_flows.py         # Dark & Light tabs, Scan/Update/Setup/Issue dialogs, resize check
│   └── test_tk_visual_flows.py         # Lite dashboard at 800x600 & 1024x768, tab switches, log stream
│
└── artifacts/                          # (gitignored) Saved MP4 failure recordings only
    └── videos/                         # Created automatically ONLY when a visual test fails
```

> [!NOTE]
> `tests/artifacts/` is added to `.gitignore` so failure videos are never committed to Git. In GitHub Actions, `tests/artifacts/videos/` is uploaded as a downloadable build artifact only when tests fail (`if: failure()`).

---

## 3. Mapping Current Test Files (Zero-Loss Migration)

No existing tests are dropped. The 3 phase/catch-all files (`test_phase1_*`, `test_phase2_*`, `test_phase4_*`, `test_v330_edge_cases.py`, `test_comprehensive_coverage.py`) are cleanly redistributed into their owning subsystem files so every test lives next to related tests.

| Current File(s) | Destination in New Structure |
| :--- | :--- |
| `test_config.py`, `test_config_edge_cases.py` | `tests/unit/core/test_config.py`, `test_config_edge_cases.py` |
| `test_daemon.py` (+ daemon parts of `phase1`/`phase2`/`v330`) | `tests/unit/core/test_daemon.py`, `test_daemon_edge_cases.py` |
| `test_detector.py` (+ cache parts of `phase2`/`comprehensive`) | `tests/unit/core/test_detector.py` |
| `test_monitor.py` (+ bounds/on_moved parts) | `tests/unit/core/test_monitor.py` |
| `test_process.py` | `tests/unit/core/test_process.py` |
| `test_quarantine.py`, `test_quarantine_edge_cases.py` (+ `phase1`/`v330`/`comprehensive`) | `tests/unit/core/test_quarantine.py`, `test_quarantine_edge_cases.py` |
| `test_scanner.py`, `test_scanner_edge_cases.py` (+ `phase1`/`phase4`/`v330`) | `tests/unit/core/test_scanner.py`, `test_scanner_edge_cases.py` |
| `test_service_manager.py` (+ `phase1`/`v330`) | `tests/unit/core/test_service_manager.py` |
| `test_setup_engine.py` (+ `phase1`/`v330`/`comprehensive`) | `tests/unit/core/test_setup_engine.py` (core) + `tests/ui/qt/test_dialogs.py` (`ClamSetupDialog`) |
| `test_system_capability.py` | `tests/unit/core/test_system_capability.py` |
| `test_telemetry.py` (+ `phase1`/`phase2`/`v330`/`comprehensive`) | `tests/unit/core/test_telemetry.py`, `test_telemetry_edge_cases.py` |
| `test_global_updater.py`, `test_updater_edge_cases.py` (+ `phase1`/`v330`) | `tests/unit/core/test_updater.py`, `test_updater_edge_cases.py` |
| `test_autostart.py`, `test_desktop_integration.py`, `test_dual_logging.py` | `tests/unit/platform/` |
| `test_build_script.py`, `test_setup_script.py`, `test_setup_edge_cases.py`, `test_version.py` | `tests/unit/packaging/` |
| `test_app_dispatch.py`, `test_gui_lifecycle.py`, `test_monitored_folders.py` (+ UI parts) | `tests/ui/qt/` |
| `test_tk_app.py` (+ tk parts of `v330`) | `tests/ui/tk/test_tk_app.py` |

> [!TIP]
> Under the repository's **zero-deletion rule**, if any old consolidated file is retired after migrating every single test function into its new destination, move the old file into `.unused-old-files/migrated-tests/` (or use `git mv` when renaming 1-to-1 files so history stays intact).

---

## 4. `ffmpeg` Retain-on-Failure App-Window Recording Design

```mermaid
flowchart TD
    Start["Visual Test Starts (@pytest.mark.visual)"] --> Check{"ffmpeg & Display Available?"}
    Check -- "No" --> RunNoRec["Run test with assertions only (graceful skip recording)"]
    Check -- "Yes" --> ShowWin["Show Qt6 or Tkinter window & get exact bbox (x, y, w, h)"]
    ShowWin --> Spawn["Spawn ffmpeg (10 fps, libx264, ultrafast, yuv420p)"]
    Spawn --> Exec["Execute UI interactions & layout/state assertions"]
    Exec --> Stop["Wait 0.3s, send 'q' to ffmpeg stdin (clean MP4 finalize)"]
    Stop --> Outcome{"Test Passed?"}
    Outcome -- "🟢 Passed" --> Delete["Delete temporary .mp4 (0 bytes kept)"]
    Outcome -- "🔴 Failed" --> Keep["Keep tests/artifacts/videos/<test_name>.mp4"]
```

### Platform Capture Matrix (`tests/helpers/ffmpeg_recorder.py`)

| Environment | Capture Input | App-Window Target | Recommended Encoding Flags |
| :--- | :--- | :--- | :--- |
| **Linux (`Xvfb` / X11)** | `-f x11grab -draw_mouse 0` | `-video_size {w}x{h} -i {DISPLAY}+{x},{y}` (even dimensions enforced for `yuv420p`) | `-r 10 -c:v libx264 -preset ultrafast -crf 28 -pix_fmt yuv420p` |
| **Windows** | `-f gdigrab -draw_mouse 0` | `-i title={window_title}` | Same lightweight flags |
| **macOS** | `-f avfoundation` | Screen capture cropped to window bbox (`-vf crop=w:h:x:y`) | Same lightweight flags |

### Important Reliability Safeguards

* **Clean finalization**: Always write `b"q"` to `ffmpeg`'s stdin (with `wait(timeout=5)`) so the MP4 `moov` atom is written properly; only fall back to `terminate()`/`kill()` if it hangs.
* **Even pixel dimensions**: H.264 `yuv420p` requires even width and height (`w & ~1`, `h & ~1`).
* **Assertions still detect bugs**: `ffmpeg` records *why* a failure happened. Visual tests still assert concrete conditions:
  * **No clipping / overflow**: widget `sizeHint()` / `winfo_reqwidth()` fits inside window bounds (`800x600`, `920x640`, `1024x768`).
  * **Theme contrast & switch**: toggling Dark ↔ Light updates active stylesheet, titlebar, and control states without crashing.
  * **Real flows**: switching all tabs, opening/closing `ScanDialog`, `ClamGlobalUpdateDialog`, `ClamSetupDialog`, `IssueDialog`, `WelcomeDialog`, and Tkinter tabs with live fake progress events.
* **Failure-only storage**: Passing runs automatically unlink their `.mp4`, keeping disk usage near zero.

---

## 5. Pytest Markers & Developer Commands

Add these markers to [`pyproject.toml`](../../pyproject.toml) under `[tool.pytest.ini_options]`:

```toml
[tool.pytest.ini_options]
pythonpath = ["src"]
testpaths = ["tests"]
markers = [
    "unit: fast pure-backend unit and edge-case tests",
    "ui: headless Qt6 and Tkinter widget interaction tests",
    "integration: cross-module and loopback mock-daemon tests",
    "visual: real rendered UI tests with ffmpeg retain-on-failure MP4 recording",
    "slow: tests that spawn real subprocesses or take >1s",
]
```

### Everyday Commands

| Goal | Command |
| :--- | :--- |
| **Run everything (normal dev)** | `.venv/bin/pytest tests/ -m "not visual" -v` |
| **Backend unit tests only (<3s)** | `.venv/bin/pytest tests/unit/ -q` |
| **Qt6 UI tests only** | `.venv/bin/pytest tests/ui/qt/ -v` |
| **Tkinter Lite tests only** | `.venv/bin/pytest tests/ui/tk/ -v` |
| **Integration tests (real loopback socket)** | `.venv/bin/pytest tests/integration/ -v` |
| **Visual tests with MP4-on-failure** | `xvfb-run -a -s "-screen 0 1280x800x24" .venv/bin/pytest tests/visual/ -v` |
| **Coverage report** | `.venv/bin/pytest tests/ -m "not visual" --cov=pyegclamui --cov-report=term-missing` |

---

## 6. Phased Implementation Plan

```mermaid
flowchart LR
    T1["Step 1: Scaffold & Markers (~0.5h)"] --> T2["Step 2: Reorganize Existing Tests (~2h)"]
    T2 --> T3["Step 3: Integration Tests & Loopback clamd (~2h)"]
    T3 --> T4["Step 4: ffmpeg Recorder + Visual Suites (~2-3h)"]
    T4 --> T5["Step 5: CI Wiring & Coverage Gate (~1h)"]
```

| Step | Scope | Deliverable | Est. Effort |
| :---: | :--- | :--- | :---: |
| **Step 1** | Update [`pyproject.toml`](../../pyproject.toml) markers + `.gitignore` (`tests/artifacts/`), add optional `[visual]` / `[dev]` extras (`pytest-qt`, `pytest-cov`). | Clean config & empty sub-folder scaffold | S (0.5h) |
| **Step 2** | Reorganize all 32 current test files into `tests/unit/`, `tests/ui/qt/`, `tests/ui/tk/` and extract shared fakes into `tests/helpers/mock_factories.py`. Verify exact test count stays **`>= 302 passed`**. | Clean layered `tests/` layout with zero lost tests | M (2h) |
| **Step 3** | Add `tests/integration/`: real local loopback mock `clamd` server (testing `PING`, `zCONTSCAN\0`, `zINSTREAM\0`, cancel), scan→quarantine→restore flow, settings batch→scanner/cache flow, and CLI smoke tests. | End-to-end offline integration coverage | M (2h) |
| **Step 4** | Build `tests/helpers/ffmpeg_recorder.py` + `tests/visual/conftest.py` (`pytest_runtest_makereport` retain-on-failure hook) + Qt6 (`pytest-qt`) and Tkinter (`tk.Tk()`) visual suites with geometry/overflow/theme/dialog assertions. | Working app-window MP4-on-failure visual tests | M (2–3h) |
| **Step 5** | Update [`.github/workflows/build.yml`](../../.github/workflows/build.yml) to install `xvfb` + `ffmpeg` on Ubuntu CI, run unit+UI+integration across all 3 OSes, run visual tests under `xvfb-run` on Linux, and upload `tests/artifacts/videos/` with `if: failure()`. | Fully automated CI with downloadable failure videos | S (1h) |

---

## 7. Review Questions Before We Start

Please confirm your preferences so we can execute cleanly:
1. **Folder layout**: Approve the `unit/` + `ui/{qt,tk}/` + `integration/` + `visual/` + `helpers/` structure inside `tests/`?
2. **Optional dependencies**: OK to add `pytest-qt` and `pytest-cov` under `[project.optional-dependencies]` (`dev` / `visual`) in [`pyproject.toml`](../../pyproject.toml)?
3. **CI scope**: Run `visual` MP4-on-failure tests on **Linux CI (`xvfb-run`) only** first (fast & reliable), or also enable `gdigrab` on Windows CI?
4. **Old catch-all files**: OK to move retired split files (`test_phase1_*`, `test_phase2_*`, `test_phase4_*`, `test_v330_edge_cases.py`, `test_comprehensive_coverage.py`) to `.unused-old-files/migrated-tests/` after verifying 100% of their tests moved safely?
