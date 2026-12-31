# pyEGClamUI v3.3.0 — Consolidated Release Notes

**Release Version:** `v3.3.0` (upgraded from `v3.2.1`)  
**Branch:** `fix/audit-hardening-and-enhancements`  
**Release Type:** Minor SemVer release (backwards-compatible new features, security hardening, bug fixes, performance optimizations, and reorganized testing architecture)

> [!IMPORTANT]
> This document consolidates all shipped work from the v3.3.0 codebase audit, test reorganization plan, and commits `2395cc9` → `6fea923` into a single release reference.
> For a short beginner-friendly overview, see [`../RELEASE_NOTES_3.3.0.md`](../RELEASE_NOTES_3.3.0.md).

---

## 1. Release Highlights

```mermaid
flowchart LR
    R["pyEGClamUI v3.3.0"] --> F["New Features<br/>(Memory Scan, Light/Dark Theme, Single-Instance)"]
    R --> S["Security & Bug Fixes<br/>(53 Done · 9 Partial · 2 Deferred)"]
    R --> P["Performance & Cleanup<br/>(1-Write Config Batch, Bounded Queues, Drop clamd)"]
    R --> T["Testing & CI Upgrade<br/>(324 Tests · Layered Folders · ffmpeg Video-on-Fail)"]
```

| Metric | `v3.2.1` Baseline | `v3.3.0` Current |
| :--- | :---: | :---: |
| **Application Version (SSOT)** | `3.2.1` | 🟢 `3.3.0` |
| **Pinned ClamAV Windows Engine** | `1.4.1` (magic bytes only) | 🟢 `1.5.5` (SHA-256 + Authenticode verified) |
| **Automated Test Suite** | `191 passed`, `1 skipped`, `1 hanging` | 🟢 **`314 passed`, `1 skipped`, `9 visual`** (`324` total) |
| **Settings Save Disk Writes** | `32` writes per click | ⚡ **`1` atomic write** via `Config.batch()` |
| **Runtime Dependencies** | Included unused `clamd>=1.0.2` | 🟢 Removed unused `clamd` |
| **CRLF Line-Ending Drift (`src/`)** | `6` mixed-ending files | 🟢 `0` CRLF files |
| **GUI Themes** | Dark only | 🟢 **Dark** & **Light** live theme switcher |
| **Uninstall Logs Cleanup** | 🟡 Missed Linux state/macOS logs | 🟢 Cleans all config, data, state & log dirs |

---

## 2. Commit History (`main` → `HEAD`)

| Commit | Phase / Scope | Summary |
| :--- | :--- | :--- |
| `2395cc9` | **Phase 0** | Fixed hanging SSH `git pull` test, added `GIT_TERMINAL_PROMPT=0`, normalized 6 CRLF files to LF, added audit report. |
| `63b2ae9` | **Phase 1** | Hardened `clamd` framing, scanner exit checks, quarantine isolation/perms, ClamAV `1.5.5` verification, `plistlib` autostart, PowerShell escaping, updater honesty, and dialog safety. |
| `c046181` | **Phase 2** | Removed `QThread.terminate()`, added daemon cancel events, `Config` lock + `batch()`, shared detector cache, throttled UI updates, bounded logs/guard pool, dropped unused `clamd`. |
| `be5fb30` | **Phase 3** | Replaced core `print()` with structured logging, switched Guest IDs to `secrets.randbelow`, removed Qt6 deprecations & dead methods, synced `setup/install.sh`. |
| `bee30f6` | **Phase 4** | Added real process Memory Scan (`psutil` + `--memory`), `LIGHT_THEME_QSS` + theme switcher, single-instance IPC, monotonic Stage 3 progress, Linux `/mnt/` & `/run/media/`, UX polish. |
| `bc2925b` | **Docs** | Marked completed (`✅`), partial (`🟡`), and deferred (`⬜`) audit items in the audit tracker. |
| `a311591` | **Release** | Bumped SSOT version `3.2.1` → `3.3.0` across `__init__.py`, `pyegclamui_installer.iss`, `README.md`, `VERSIONING.md`, and `CONFIG_SCHEMA.md`. |
| `41cd178` | **Docs** | Added beginner-friendly [`../RELEASE_NOTES_3.3.0.md`](../RELEASE_NOTES_3.3.0.md) and synced subsystem docs & docstrings. |
| `2fca3c4` | **Deep Review** | Fixed null-byte `ValueError`, `: ` in `FOUND` paths, Stage 3 `85%` cap, `__main__.py` restart, modal-outside-batch, quarantine rollback; added 45 edge-case tests. |
| `6fea923` | **Testing & Uninstall** | Reorganized `tests/` into layered folders, added integration & visual suites with `ffmpeg` retain-on-failure MP4, updated CI workflow, added [`../../tests/README.md`](../../tests/README.md), fixed `--uninstall` log purge, documented one-liner uninstalls. |

---

## 3. What Was Added, Changed, Fixed & Secured

### Added
* **Real Process Memory Scan (`UX-03`)**: [`ClamScanner.get_running_process_targets()`](../../src/pyegclamui/core/scanner.py) enumerates unique accessible executable binaries backing active processes via `psutil`, skips unreadable/deleted PIDs gracefully, reports skipped count in the UI, and adds `--memory` to `pyegclamui-scan`.
* **Light & Dark Theme Switcher (`UX-04`)**: Added `LIGHT_THEME_QSS`, `get_theme_qss()`, native caption support via `apply_window_theme()`, and **Settings → Appearance Theme** (`Dark` / `Light`) persisting to `config.json`.
* **Single-Instance Focus (`UX-01`)**: `QLocalServer` / `QLocalSocket` in [`app.py`](../../src/pyegclamui/gui/app.py) raises and focuses the existing window on relaunch instead of spawning duplicate tray icons.
* **Layered Testing & `ffmpeg` Failure Recording**: Reorganized `tests/` with `unit/`, `ui/{qt,tk}/`, `integration/` (including a real local loopback TCP mock `clamd` server), `visual/`, and `helpers/ffmpeg_recorder.py` (`retain-on-failure` MP4 recordings in gitignored `tests/artifacts/videos/`).
* **Uninstall One-Liners & Guides**: Documented Windows, Linux, macOS, cloned-repo, and `pip` install/uninstall one-liners in [`../../README.md`](../../README.md) and created [`../../tests/README.md`](../../tests/README.md) and [`../RELEASE_NOTES_3.3.0.md`](../RELEASE_NOTES_3.3.0.md).

### Security Hardening
* **`clamd` Protocol Injection Protection (`SEC-01`)**: Rejects `\r`, `\n`, and `\0` **before** calling `Path.resolve()` (preventing embedded null-byte `ValueError`), uses null-terminated `z<VERB> <path>\0` framing, and splits `FOUND` safely even when paths contain `: `.
* **ClamAV Windows `1.5.5` Integrity Verification (`SEC-02`, `SEC-07`, `SEC-11`)**: Upgraded pinned version from `1.4.1` to `1.5.5`, downloads into `tempfile.TemporaryDirectory`, validates official `Cisco-Talos/clamav` GitHub Release SHA-256 digest + Windows Authenticode signature before `msiexec.exe`, and uses least-privilege `KEY_READ | KEY_SET_VALUE` with exact PATH segment matching.
* **Quarantine Vault Hardening (`SEC-03`)**: Refuses symlinks, sanitizes filenames, enforces vault containment across `list`/`restore`/`delete`, writes metadata atomically with best-effort rollback on failure, and locks vaulted files & `.json` manifests to `0o600` on POSIX.
* **No Silent Permanent Delete (`SEC-05`)**: Removed `os.remove()` fallback when `send2trash` fails; reports `Trash Failed` instead.
* **Platform & Privacy Safety (`SEC-04`, `SEC-06`, `SEC-08`, `SEC-09`, `SEC-10`)**: Switched macOS plist generation to stdlib `plistlib`, hardened PowerShell quoting + `WAIT_TIMEOUT` handling, improved `sanitize_log_text()` (preserves user prose & generic words like `app`/`log`/`johnson`, masks case-insensitive paths/emails/non-local IPs), validated `firebase_project_id`, and enforced `0o700` on POSIX config/data/log directories.

### Bug Fixes & Performance
* **Zero False-Clean Scans (`BUG-02`)**: Checks ClamAV exit codes (`0` clean, `1` threat, `2`/other error) and stops fabricating `len(targets)` on failure.
* **Safe Cooperative Shutdown (`BUG-03`, `BUG-06`, `BUG-07`, `BUG-08`)**: Removed all `QThread.terminate()` calls, added `cancel_event` to daemon scans, made `ScanDialog.reject()` (`Escape`) stop workers safely, and quit cleanly when `close_to_tray=False`.
* **Honest 4-Stage Update Pipeline (`BUG-04`, `BUG-05`, `BUG-16`, `BUG-19`, `UX-02`)**: Reports real failure status when `freshclam` fails, skips `pip install` on frozen apps or outside `.venv`, adds `GIT_TERMINAL_PROMPT=0`, maps Stage 3 `freshclam` download and `"Signatures updated"` progress cleanly into `55%–85%`, restarts cleanly for `__main__.py` module runs, and returns `False` on unparseable DB dates.
* **Concurrency & Memory Bounds (`BUG-13`, `BUG-14`, `PERF-01`, `PERF-03`–`PERF-10`)**: Added `Config` `threading.RLock()`, type validation, and atomic `Config.batch()` (`32` → `1` write); shared thread-safe `ClamEngineDetector` TTL/PE cache; throttled `ScanDialog` updates (10 Hz) and capped `tk_app` queue drains (50 items/tick); capped console logs (`1,500` lines) and `DebouncedScanHandler.pending_files` (`5,000`); dispatched guard scans on `ThreadPoolExecutor(max_workers=2)`; used single-`PING` latency checks, in-memory log byte tracking, `deque(maxlen=...)` log tailing; dropped unused `clamd` package.
* **Tkinter Lite & Settings Fixes (`BUG-09`–`BUG-12`, `BUG-15`, `BUG-17`, `BUG-18`, `BUG-21`–`BUG-23`)**: Fixed `None` latency formatting, Windows socket path parsing & port `1–65535` validation (warning outside `Config.batch()`), stale email clearing on Guest ID revert, `IssueDialog` closed-widget safety, `tk_app` failure popups / DB status refresh / update cancel on close / live elapsed timer, `Empty Vault` empty-state guard, Linux `/mnt/` & `/run/media/` Full Scan mounts, `setup_dialog` bounded resize, and `setup/setup.py --uninstall` Linux (`~/.local/state/pyegclamui/`) & macOS (`~/Library/Logs/pyEGClamUI/`) log cleanup.

### Removed & Deprecated Cleanup
* Removed unused `clamd>=1.0.2` dependency from [`../../pyproject.toml`](../../pyproject.toml), [`../../requirements.txt`](../../requirements.txt), and [`../../scripts/build.py`](../../scripts/build.py).
* Removed deprecated Qt 6 attributes (`AA_EnableHighDpiScaling`, `AA_UseHighDpiPixmaps`) and dead unreferenced methods in [`main_window.py`](../../src/pyegclamui/gui/main_window.py).
* Replaced raw core `print()` error calls with structured `logger` output and switched Guest ID generation to `secrets.randbelow()`.

---

## 4. Audit Tracker Rollup (64 Total Items)

Rollup of all items tracked during the v3.3.0 codebase audit (prior planning docs archived locally under `.unused-old-files/archived-progress-docs/`):

| Status | Count | Items |
| :--- | :---: | :--- |
| ✅ **Done** | **53** | `BUG-01`–`BUG-23`, `PERF-01`, `PERF-03`–`PERF-10`, `SEC-01`–`SEC-11`, `QUAL-05`, `QUAL-06`, `QUAL-08`, `UX-01`–`UX-05`, `UX-10`, `UX-11` |
| 🟡 **Partial** | **9** | `PERF-02` (remaining sync `MainWindow`/`tk_app` init checks), `QUAL-03` (standalone PS1 URLs kept), `QUAL-04` (inline QSS migration deferred), `QUAL-07` (`get_local_ip` kept for test), `UX-06` (`MainWindow` label eliding), `UX-07` (post-scan tray summary & `freshclam.conf` sync), `UX-08` (full shortcuts/focus rings), `UX-09` (guard recursive option), `UX-12` (screen DPR passed by callers) |
| ⬜ **Deferred** | **2** | `QUAL-01` (split `main_window.py` & `setup/setup.py`), `QUAL-02` (DI for `pytest`/`mock_calls` checks) |

---

## 5. Testing & CI Summary (`324` Collected Tests)

Full guide: [`../../tests/README.md`](../../tests/README.md):

* **`tests/unit/{core,platform,packaging}/`** — Isolated backend, OS helper, packaging, and `ffmpeg` recorder unit tests.
* **`tests/ui/{qt,tk}/`** — Headless Qt6 widget/dialog/tray/icon/theme tests and Tkinter Lite dashboard/queue tests.
* **`tests/integration/`** — Real local loopback TCP mock `clamd` server (`PING`, `VERSION`, `RELOAD`, `zCONTSCAN\0`, `zINSTREAM\0`), scan→quarantine→restore round-trip, `Config.batch()`→scanner flags & cache invalidation, and CLI `--help` smoke tests.
* **`tests/visual/`** — `9` `@pytest.mark.visual` tests for Dark/Light `MainWindow` tabs, Qt dialogs, and Tkinter Lite (`800x600`, `1024x768`) with `ffmpeg` retain-on-failure MP4 recording (`tests/artifacts/videos/`).
* **CI Workflow** ([`../../.github/workflows/build.yml`](../../.github/workflows/build.yml)) — Installs `xvfb` + `ffmpeg` on Ubuntu, runs `-m "not visual"` on Windows/Linux/macOS, runs `-m visual` under `xvfb-run` on Ubuntu, and uploads failure MP4s only `if: failure()`.

### Verification Commands

```bash
# Non-visual suite (verified locally: 314 passed, 1 skipped, 9 deselected in 9.52s)
.venv/bin/pytest tests/ -m "not visual" -q

# Visual suite on a Linux VM with Xvfb + ffmpeg retain-on-failure
PYEGCLAMUI_VISUAL=1 xvfb-run -a -s "-screen 0 1280x800x24" .venv/bin/pytest tests/visual/ -v

# Visual suite on a visible desktop VM
PYEGCLAMUI_VISUAL=1 .venv/bin/pytest tests/visual/ -v
```

> [!TIP]
> **Post-Release Follow-Up:** Run the `9` visual tests on your VM, open a PR from `fix/audit-hardening-and-enhancements` into `main` to verify all 3 OS CI matrices, and tag `v3.3.0` to trigger release builds (`pyEGClamUI-v3.3.0-Windows-Setup.exe`, Linux `.tar.gz`, macOS `.zip`).
