# What Changed in pyEGClamUI v3.3.0 (Beginner-Friendly Guide)

This guide explains every major improvement shipped in **pyEGClamUI v3.3.0** in plain English—what was fixed, why it matters for your safety and speed, and where each piece lives in the code.

> [!NOTE]
> Version `3.3.0` is a **backwards-compatible upgrade** over `3.2.1`. All existing settings and quarantined files continue to work without manual migration.
> Test suite result: 🟢 **`219 passed, 1 skipped` in under 5 seconds** (previously `191 passed` with 1 hanging test).

---

## 1. Quick Overview

```mermaid
flowchart LR
    V321["pyEGClamUI v3.2.1"] --> S["Stronger Security<br/>(Safe daemon, verified MSI, vault lock)"]
    V321 --> B["Reliable Scans & Updates<br/>(No false-clean results, safe shutdown)"]
    V321 --> P["Faster & Lighter<br/>(1 config write, throttled UI, no clamd pkg)"]
    V321 --> U["Better Everyday UX<br/>(Light/Dark theme, Memory Scan, 1 window)"]
```

| Area | Before (`v3.2.1`) | Now (`v3.3.0`) | Why It Matters |
| :--- | :--- | :--- | :--- |
| **Scan accuracy** | 🟡 Ignored ClamAV exit codes; could show "Clean" on crash | 🟢 Checks exit code (`0` clean, `1` threat, `2` error) | You are never tricked into thinking a broken scan was safe |
| **Memory Scan** | 🟡 Only scanned the `TEMP` / `/tmp` folder | 🟢 Scans executable files of running processes (`psutil`) | Actually inspects active programs running on your computer |
| **Appearance** | ⚪ Dark theme only | 🟢 **Dark** and **Light** themes with live switcher | Choose the look that feels easiest on your eyes |
| **Multiple launches** | 🟡 Opening the app twice made two tray icons | 🟢 Focuses the already-open window | Prevents duplicate background watchers scanning the same file |
| **Delete to Trash failure** | 🔴 Silently permanently deleted the file | 🟢 Reports `Trash Failed` and leaves the file untouched | Protects you from losing files without permission |
| **Windows ClamAV download** | 🔴 Pinned `1.4.1`, checked only 4 magic bytes | 🟢 Pinned `1.5.5`, verifies SHA-256 + Authenticode | Prevents installing outdated or tampered installers |
| **Settings save speed** | 🟡 Wrote `config.json` **32 separate times** | 🟢 Batches into **1 atomic disk write** | Faster saves and lower risk of file wear/corruption |
| **Automated tests** | 🔴 1 test hung on a live SSH `git pull` | 🟢 Runs 100% offline in ~5 seconds | Contributors can run `pytest` safely anywhere |

---

## 2. Security & Safety Fixes Explained

* **Safe `clamd` Communication (`SEC-01`)** — [`daemon.py`](../src/pyegclamui/core/daemon.py)
  Previously, file paths were sent with newline framing (`CONTSCAN <path>\n`). A weird filename containing a newline could sneak in a second command like `SHUTDOWN`. Now pyEGClamUI rejects control characters (`\r`, `\n`, `\0`) and uses ClamAV's null-terminated framing (`zCONTSCAN <path>\0`).
* **Verified ClamAV Windows Installer (`SEC-02`, `SEC-07`, `SEC-11`)** — [`setup_engine.py`](../src/pyegclamui/core/setup_engine.py), [`package_windows_installer.py`](../scripts/package_windows_installer.py)
  The fallback Windows download was updated from `1.4.1` to stable **`1.5.5`**. Downloads now go into a private temporary folder (`tempfile.TemporaryDirectory`), check the official SHA-256 hash from GitHub Releases (`Cisco-Talos/clamav`), and verify Windows' digital Authenticode signature before running `msiexec.exe`. PATH registration also requests only the permissions it needs (`KEY_READ | KEY_SET_VALUE`) and matches full folder entries instead of substrings.
* **Stricter Quarantine Vault (`SEC-03`)** — [`quarantine.py`](../src/pyegclamui/core/quarantine.py)
  Quarantining a shortcut/symlink used to move the real target file instead of refusing the link. Now symlinks are skipped, filenames are sanitized, restored/deleted paths are verified to stay strictly inside the vault folder, metadata is written atomically, and both `.quarantine` files and `.json` manifests are locked to owner-only permissions (`0o600`).
* **No Silent Permanent Delete (`SEC-05`)** — [`scanner.py`](../src/pyegclamui/core/scanner.py)
  If moving a detected file to the OS Trash / Recycle Bin fails (for example, on a network drive), pyEGClamUI no longer falls back to permanent `os.remove()`. It clearly reports `Trash Failed` so you stay in control.
* **Escaped Startup Entries & Elevation Args (`SEC-04`, `SEC-06`)** — [`autostart.py`](../src/pyegclamui/core/autostart.py), [`service_manager.py`](../src/pyegclamui/core/service_manager.py)
  macOS `.plist` files are now generated safely with Python's built-in `plistlib` (no raw XML string pasting). Windows PowerShell elevation arguments escape quotes and strip control characters, and wait timeouts are detected cleanly instead of reporting exit code `259`.
* **Stronger Privacy Scrubbing (`SEC-08`, `SEC-09`, `SEC-10`)** — [`telemetry.py`](../src/pyegclamui/core/telemetry.py), [`config.py`](../src/pyegclamui/core/config.py)
  Log sanitizing now masks case-insensitive Windows paths, emails, and non-local IPv4 addresses without rewriting the user's own bug description. Firebase project IDs are validated against a strict pattern, and config/data/log directories use owner-only `0o700` permissions on Linux/macOS.

---

## 3. Correctness & Reliability Fixes Explained

* **Honest Scan Results (`BUG-02`)** — [`scanner.py`](../src/pyegclamui/core/scanner.py)
  ClamAV returns `0` (clean), `1` (threat found), or `2` (error). Earlier versions ignored that code and could mark a crashed scan as "clean". Now non-`0`/`1` exit codes are always surfaced as errors.
* **Safe Background Shutdown (`BUG-03`, `BUG-06`, `BUG-07`, `BUG-08`)** — [`scan_dialog.py`](../src/pyegclamui/gui/scan_dialog.py), [`setup_dialog.py`](../src/pyegclamui/gui/setup_dialog.py), [`update_dialog.py`](../src/pyegclamui/gui/update_dialog.py), [`main_window.py`](../src/pyegclamui/gui/main_window.py)
  Force-killing a thread (`QThread.terminate()`) can corrupt open files. All dialogs now ask workers to stop cleanly (`scanner.stop()`, `pipeline.cancel()`, `is_cancelling`, and a `cancel_event` for socket scans). Pressing `Escape` in `ScanDialog` stops the scan safely, and closing the main window with **Minimize to tray** turned off now exits the app cleanly.
* **Honest 4-Stage Update Pipeline (`BUG-04`, `BUG-05`, `BUG-16`, `BUG-19`)** — [`updater.py`](../src/pyegclamui/core/updater.py), [`update_dialog.py`](../src/pyegclamui/gui/update_dialog.py)
  The updater no longer says "Completed Successfully" if `freshclam` fails, skips `pip install` on frozen apps or outside a `.venv`, reports unparseable database dates as `False`, and restarts cleanly whether launched via `python main.py`, `python -m pyegclamui`, or a compiled binary.
* **Smarter Settings & Lite GUI Fixes (`BUG-09`–`BUG-18`, `BUG-20`–`BUG-23`)**
  Windows socket paths like `C:\clamav\clamd.sock` are no longer confused with `host:port`, ports are checked to be `1–65535`, reverting to a Guest ID clears any old saved email, `IssueDialog` safely ignores late callbacks if closed early, and **pyEGClamUI Lite** (`tk_app.py`) now shows error popups on update failure, refreshes its database status label, and cancels active updates on close.

---

## 4. Speed, Memory & Dependency Improvements

* **Batched Atomic Settings Saves (`PERF-03`)** — [`config.py`](../src/pyegclamui/core/config.py)
  Using `with self.config.batch():` collects all setting updates in memory and writes `config.json` **once** safely via temp file + atomic replace. `Config` is also protected by a `threading.RLock()` and ignores corrupted non-dict JSON sections.
* **Smooth UI During Fast Scans (`PERF-01`, `PERF-04`, `PERF-05`)** — [`scan_dialog.py`](../src/pyegclamui/gui/scan_dialog.py), [`tk_app.py`](../src/pyegclamui/gui/tk_app.py), [`monitor.py`](../src/pyegclamui/core/monitor.py)
  Qt throttles file-path updates to ~10 times per second (after showing the very first file immediately), and Tkinter processes at most 50 queued events per tick. Console logs are capped at 1,500 lines, Real-Time Guard caps queued files at 5,000, and scans run on a bounded 2-worker pool so one huge archive does not stall every other file.
* **Shared Detector Cache & Lighter Footprint (`BUG-13`, `PERF-06`–`PERF-10`)** — [`detector.py`](../src/pyegclamui/core/detector.py), [`logger.py`](../src/pyegclamui/core/logger.py), [`pyproject.toml`](../pyproject.toml)
  All components share one thread-safe ClamAV detection/PE cache so updates refresh everywhere at once. Daemon status checks measure latency in a single `PING`, the logger tracks file size in memory instead of calling `stat()` on every line, log tailing uses `deque(maxlen=...)`, and the **unused `clamd` package** was removed.

---

## 5. New User-Facing Features

* **Real Process Memory Scan (`UX-03`)** — [`scanner.py`](../src/pyegclamui/core/scanner.py), [`main_window.py`](../src/pyegclamui/gui/main_window.py)
  Clicking **Scan Memory** (or running `pyegclamui-scan --memory`) inspects unique executable binaries backing active running processes using `psutil`, deduplicates shared binaries, skips protected system processes gracefully, and tells you how many were skipped.
* **Light & Dark Theme Switcher (`UX-04`)** — [`styles.py`](../src/pyegclamui/gui/styles.py), [`platform_theme.py`](../src/pyegclamui/gui/platform_theme.py), [`main_window.py`](../src/pyegclamui/gui/main_window.py)
  Go to **Settings → Appearance Theme** to switch between **Dark** and **Light**. The stylesheet and native window titlebar update immediately and save to `config.json`.
* **Single-Instance Focus (`UX-01`)** — [`app.py`](../src/pyegclamui/gui/app.py)
  A lightweight local socket (`QLocalServer`) ensures only one Qt dashboard runs at a time; launching it again simply raises and focuses the existing window.
* **Everyday Polish (`UX-02`, `UX-05`, `UX-06`, `UX-07`, `UX-09`–`UX-11`)**
  Stage 3 `freshclam` download progress now maps smoothly into `55%–85%` (never jumps backward), Linux Full Scan includes `/mnt/` and `/run/media/`, verbose setup console toggles back to its original window height, **Empty Vault** skips confirming when already empty, and **pyEGClamUI Lite** ticks elapsed time every second even while scanning a single large file.

---

## 6. Related Documentation & Tests

* **Consolidated Release Notes & Audit Rollup**: [`progress/release-3.3.0-notes.md`](progress/release-3.3.0-notes.md)
* **Security Model**: [`SECURITY_MODEL.md`](SECURITY_MODEL.md)
* **Scanner Architecture**: [`SCANNER_ENGINE.md`](SCANNER_ENGINE.md)
* **GUI Design System**: [`GUI_DESIGN_SYSTEM.md`](GUI_DESIGN_SYSTEM.md)
* **New Regression Tests**:
  * [`../tests/unit/core/test_security_and_bugs.py`](../tests/unit/core/test_security_and_bugs.py)
  * [`../tests/unit/core/test_perf_and_concurrency.py`](../tests/unit/core/test_perf_and_concurrency.py)
  * [`../tests/ui/qt/test_ux_and_features.py`](../tests/ui/qt/test_ux_and_features.py)
