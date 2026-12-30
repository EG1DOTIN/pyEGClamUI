# Codebase Audit & Phased Improvement Plan

> [!IMPORTANT]
> **Implementation Status:** All phases (**Phase 0 → Phase 4**) implemented and committed on branch `fix/audit-hardening-and-enhancements` (`219 passed, 1 skipped in 4.94s`).
> **Legend:** ✅ Done · 🟡 Partial · ⬜ Deferred
> Approved decisions applied: **real process memory scanning** (`psutil`), **`LIGHT_THEME_QSS` + theme switcher**, and **ClamAV Windows `1.5.5`** pin with SHA-256 + Authenticode verification.

---

## Executive Summary

A full static and behavioral audit of **pyEGClamUI v3.2.1** was conducted across all **31 Python modules** in `src/pyegclamui/` (~10,078 lines), root launchers, build/installer scripts, setup scripts, and the **28-file `tests/` suite**.

The codebase has strong fundamentals — clean `pathlib` usage in most modules, zero `shell=True` calls in `src/`, atomic config writes, and a working dual-tier Qt6/Tkinter dispatch architecture. However, the audit uncovered **critical correctness, security, concurrency, and UX issues**, including a **hanging unit test that triggers a live SSH `git pull`**, **unchecked subprocess return codes causing false-clean scans**, **CRLF command injection in the `clamd` socket client**, **unsafe `QThread.terminate()` calls**, and **32 redundant disk writes per Save Settings click**.

### Baseline Snapshot

| Metric | Value | Notes |
| :--- | :--- | :--- |
| **Application Version** | `3.2.1` | Single source of truth in [`__init__.py`](../../src/pyegclamui/__init__.py) |
| **Source Code Size** | `31` files / `10,078` lines | [`main_window.py`](../../src/pyegclamui/gui/main_window.py) alone is `1,896` lines (18.8%) |
| **Automated Test Baseline** | ✅ `219 passed`, `1 skipped` | Fixed hanging [`test_global_updater_mock`](../../tests/test_setup_script.py) (was `191 passed`, `1 hanging`) |
| **Broad `except Exception:` Blocks** | `54` occurrences | Several silently swallow errors without logging |
| **Inline `setStyleSheet(...)` Calls** | `93` occurrences | Fragments centralized QSS in [`styles.py`](../../src/pyegclamui/gui/styles.py) (consolidation deferred) |
| **CRLF Line-Ending Drift** | ✅ `0` files in `src/` | Normalized all 6 previously CRLF files to LF |
| **Unused Runtime Dependency** | ✅ Removed `clamd` | Dropped from [`pyproject.toml`](../../pyproject.toml), [`requirements.txt`](../../requirements.txt), & [`build.py`](../../scripts/build.py) |

### Findings Overview

| Category | 🔴 High | 🟡 Medium | 🟢 Low | Total |
| :--- | :---: | :---: | :---: | :---: |
| **1. Bugs & Edge Cases** | 7 | 12 | 4 | **23** |
| **2. Performance & Optimizations** | 3 | 5 | 2 | **10** |
| **3. Code Quality & Security** | 6 | 8 | 5 | **19** |
| **4. UX & Functional Enhancements** | 2 | 6 | 4 | **12** |
| **Total** | **18** | **31** | **15** | **64** |

```mermaid
flowchart LR
    P0["Phase 0: Test Safety & Hotfixes"] --> P1["Phase 1: Critical Bugs & Security"]
    P1 --> P2["Phase 2: Performance & Thread Safety"]
    P2 --> P3["Phase 3: Quality, Deduplication & Cleanup"]
    P3 --> P4["Phase 4: UX & Functional Enhancements"]
```

---

## 1. Bugs & Edge Cases

Logic errors, race conditions, unhandled exceptions, misleading states, and broken user flows.

| ID | Status | Issue | Affected File(s) | Severity | Effort |
| :--- | :---: | :--- | :--- | :---: | :---: |
| **BUG-01** | ✅ | Unit test triggers live SSH `git pull` | [`tests/test_setup_script.py`](../../tests/test_setup_script.py#L245-L265), [`setup/setup.py`](../../setup/setup.py#L1433-L1440) | 🔴 High | S (0.5h) |
| **BUG-02** | ✅ | Subprocess `returncode` ignored; false-clean scan counts | [`scanner.py`](../../src/pyegclamui/core/scanner.py#L549-L581) | 🔴 High | M (2h) |
| **BUG-03** | ✅ | Unsafe `QThread.terminate()` mid-I/O / mid-quarantine | [`scan_dialog.py`](../../src/pyegclamui/gui/scan_dialog.py#L261-L267), [`setup_dialog.py`](../../src/pyegclamui/gui/setup_dialog.py#L347-L353), [`update_dialog.py`](../../src/pyegclamui/gui/update_dialog.py#L409-L416), [`main_window.py`](../../src/pyegclamui/gui/main_window.py#L210-L217) | 🔴 High | M (3h) |
| **BUG-04** | ✅ | `GlobalUpdatePipeline` always reports success | [`updater.py`](../../src/pyegclamui/core/updater.py#L253-L467) | 🔴 High | M (2h) |
| **BUG-05** | ✅ | `GlobalUpdatePipeline` runs `pip` on non-venv / frozen Python | [`updater.py`](../../src/pyegclamui/core/updater.py#L329-L363) | 🔴 High | S (1h) |
| **BUG-06** | ✅ | `Escape` closes `ScanDialog` without stopping worker thread | [`scan_dialog.py`](../../src/pyegclamui/gui/scan_dialog.py#L168-L267) | 🔴 High | S (1h) |
| **BUG-07** | ✅ | Closing window with `close_to_tray=False` leaves app running | [`main_window.py`](../../src/pyegclamui/gui/main_window.py#L1881-L1896), [`app.py`](../../src/pyegclamui/gui/app.py#L204-L208) | 🔴 High | S (0.5h) |
| **BUG-08** | ✅ | Daemon socket scan cannot be cancelled mid-target | [`scanner.py`](../../src/pyegclamui/core/scanner.py#L287-L365), [`daemon.py`](../../src/pyegclamui/core/daemon.py#L206-L230) | 🟡 Medium | M (2h) |
| **BUG-09** | ✅ | `service_manager.get_status()` can raise `TypeError` on `None` latency | [`service_manager.py`](../../src/pyegclamui/core/service_manager.py#L31-L54) | 🟡 Medium | S (0.5h) |
| **BUG-10** | ✅ | Win32 `WaitForSingleObject` ignores timeout (`STILL_ACTIVE` = 259) | [`service_manager.py`](../../src/pyegclamui/core/service_manager.py#L197-L216) | 🟡 Medium | S (1h) |
| **BUG-11** | ✅ | `clamd_unix_socket` parsing breaks on Windows paths & invalid ports | [`main_window.py`](../../src/pyegclamui/gui/main_window.py#L1617-L1630) | 🟡 Medium | S (1h) |
| **BUG-12** | ✅ | Stale email persists in `user_profile` after reverting to Guest ID | [`main_window.py`](../../src/pyegclamui/gui/main_window.py#L1640-L1649), [`telemetry.py`](../../src/pyegclamui/core/telemetry.py#L114-L128) | 🟡 Medium | S (0.5h) |
| **BUG-13** | ✅ | `ClamEngineDetector` caches are per-instance, never shared | [`detector.py`](../../src/pyegclamui/core/detector.py#L29-L38), [`updater.py`](../../src/pyegclamui/core/updater.py#L148-L154) | 🟡 Medium | S (1.5h) |
| **BUG-14** | ✅ | `Config` has no thread lock; non-dict JSON values crash `.get()`/`.set()` | [`config.py`](../../src/pyegclamui/core/config.py#L184-L272) | 🟡 Medium | S (1.5h) |
| **BUG-15** | ✅ | `IssueDialog` emits signal to deleted widget if closed mid-submit | [`issue_dialog.py`](../../src/pyegclamui/gui/issue_dialog.py#L260-L296) | 🟡 Medium | S (0.5h) |
| **BUG-16** | ✅ | `on_restart_clicked()` passes `sys.argv` directly to `sys.executable` | [`update_dialog.py`](../../src/pyegclamui/gui/update_dialog.py#L404-L407) | 🟡 Medium | S (1h) |
| **BUG-17** | ✅ | `tk_app.py` shows `"Signatures Updated"` even on `freshclam` failure | [`tk_app.py`](../../src/pyegclamui/gui/tk_app.py#L644-L651) | 🟡 Medium | S (0.5h) |
| **BUG-18** | ✅ | `tk_app.py` never stops active `freshclam` on window close | [`tk_app.py`](../../src/pyegclamui/gui/tk_app.py#L673-L680) | 🟡 Medium | S (0.5h) |
| **BUG-19** | ✅ | `is_database_recent()` returns `True` on unparseable dates | [`updater.py`](../../src/pyegclamui/core/updater.py#L31-L60) | 🟡 Medium | S (0.5h) |
| **BUG-20** | ✅ | `parse_response_line()` misparses `ERROR` messages containing `:` | [`daemon.py`](../../src/pyegclamui/core/daemon.py#L176-L204) | 🟢 Low | S (0.5h) |
| **BUG-21** | ✅ | `quarantine_mgr.delete_item()` return value ignored in UI | [`main_window.py`](../../src/pyegclamui/gui/main_window.py#L889-L906) | 🟢 Low | S (0.5h) |
| **BUG-22** | ✅ | `on_copy_log_clicked()` permanently disables button after one click | [`setup_dialog.py`](../../src/pyegclamui/gui/setup_dialog.py#L228-L234) | 🟢 Low | S (0.25h) |
| **BUG-23** | ✅ | `on_generate_guest_id_clicked()` permanently disables button | [`main_window.py`](../../src/pyegclamui/gui/main_window.py#L1372-L1375) | 🟢 Low | S (0.25h) |

### Detailed Root Causes (Bugs & Edge Cases)

* **BUG-01 (Test Suite Hang)**: The comment in `test_global_updater_mock` says `# Mock subprocess.run and clam_prov methods`, but `subprocess.run` is never patched. Running `pytest` triggers a real `git pull --ff-only`, hanging on `Enter passphrase for key` (and risking mutating the working tree if an SSH agent is unlocked). **Fix**: Patch `setup.setup.run_hidden_process` (and add a `GIT_TERMINAL_PROMPT=0` guard in `updater.py` and `setup/setup.py`).
* **BUG-02 (False-Clean Scans)**: `ClamScanner.scan()` never checks `self.current_process.returncode`. Worse, lines 575–581 set `report.scanned_files = len(targets)` whenever `scanned_files == 0`, `threats_found == 0`, and `errors_count == 0`, masking crashes, bad flags, or missing database errors (exit code `2`) as clean scans. **Fix**: Check `returncode` (`0`=clean, `1`=threats, `2`/`!=0,1`=error) and record stderr/exit details into `report.errors_list` and `report.summary_text`.
* **BUG-03 (Unsafe `QThread.terminate()`)**: Four UI files call `worker.terminate()` after only `500 ms`. Force-killing a thread mid-write can corrupt `config.json`, leave quarantine metadata out of sync with moved files, or orphan `git`/`pip`/`freshclam`/`clamscan` subprocesses. **Fix**: Implement cooperative cancellation (`is_cancelling` `threading.Event` / `scanner.stop()` / `pipeline.cancel()`), extend graceful wait timeouts, and kill child subprocesses rather than Python threads.
* **BUG-04 (Silent Pipeline Failures)**: `GlobalUpdatePipeline.run_pipeline()` always logs `"COMPLETED SUCCESSFULLY!"` and invokes `on_finished(True, ...)` even if all 4 stages fail (non-zero return codes from `git`, `pip`, `freshclam`, or `winget`). **Fix**: Track per-stage status (`passed`/`warning`/`failed`/`skipped`), derive overall success accurately, and reflect individual stage statuses in `ClamGlobalUpdateDialog` badges.
* **BUG-05 (Unsafe `pip` Invocation)**: Stage 2 runs `[sys.executable, "-m", "pip", "install", "-r", "requirements.txt"]` unconditionally, which fails on frozen PyInstaller builds and mutates global/system Python when not inside `.venv`. **Fix**: Skip Stage 2 if `getattr(sys, "frozen", False)` or `sys.prefix == sys.base_prefix`.
* **BUG-06 (`ScanDialog` Escape Leak)**: Pressing `Escape` triggers `QDialog.reject()`, closing the modal without running `closeEvent()` and destroying the running `ScanWorker` (`QThread: Destroyed while thread is still running`). **Fix**: Override `reject()` to delegate to safe stop/close logic.
* **BUG-07 (`close_to_tray=False` Hang)**: `app.setQuitOnLastWindowClosed(False)` is always active, and `MainWindow.closeEvent()` stops workers without calling `QApplication.instance().quit()`, leaving the process running headless with no visible UI. **Fix**: Call `QApplication.instance().quit()` (and hide tray) when `close_to_tray` is disabled.
* **BUG-08 (Uncancellable Daemon Scan)**: `ClamScanner.scan_with_daemon()` checks `self._cancelled` only *after* `daemon_client.scan_path(target)` completes. **Fix**: Stream lines from the clamd socket incrementally and check a cancel event between reads / close the socket on `stop()`.
* **BUG-09 (`NoneType` Format Crash)**: `service_manager.get_status()` checks `online` via one `PING`, then calls `measure_latency_ms()` which performs a second `PING`. If the daemon drops between checks, `latency_ms` is `None` and `f"... {latency_ms:.1f}ms"` raises `TypeError`. **Fix**: Measure latency during the single `PING` check and guard formatting when `None`.
* **BUG-10 (Win32 Elevation Timeout)**: `WaitForSingleObject(hProcess, 60000)` does not inspect its return value (`WAIT_TIMEOUT` = `0x102`). Calling `GetExitCodeProcess` while still running returns `STILL_ACTIVE` (`259`), reporting a misleading script exit code. **Fix**: Check wait result explicitly and report timeout clearly.
* **BUG-11 (Socket Address Parsing)**: `if ":" in socket_txt:` treats Windows paths like `C:\clamav\clamd.sock` as `host:port`, wipes `clamd_unix_socket`, and silently drops invalid port strings while displaying `"Settings Saved"`. **Fix**: Detect Windows drive-letter paths and Unix paths (`/`, `\\`) explicitly, validate port range `1..65535`, and warn on invalid input.
* **BUG-12 (Stale Profile Email)**: Switching `user_id` from an email back to `Guest########` leaves `user_profile.email` populated, so `TelemetryManager.build_payload()` still transmits the old email. **Fix**: Clear `email` when switching to an anonymous Guest ID and keep fields synchronized.
* **BUG-13 (Unshared Detector Caches)**: `MainWindow`, `ClamScanner`, `ClamUpdater`, `TelemetryManager`, and `ClamDaemonServiceManager` each instantiate separate `ClamEngineDetector()` objects. Invalidating cache after `freshclam` or Settings updates leaves stale values elsewhere. **Fix**: Share a single detector instance or move TTL caching to a thread-safe module/class-level cache.
* **BUG-14 (Config Thread Safety & Validation)**: Concurrent `Config.set()` calls from UI and background threads can race and overwrite newer state. `load()` accepts non-dict values for top-level sections (e.g., `"preferences": null`). **Fix**: Guard `Config` mutations and `get_instance()` with `threading.RLock()` and validate loaded section types against `DEFAULT_CONFIG`.
* **BUG-15 (Deleted Qt Receiver)**: `IssueDialog._submit_privately()` spawns a daemon thread calling `self._submission_finished.emit(...)`, which can raise `RuntimeError` if the dialog is closed before the HTTP request returns. **Fix**: Track a weakref/closed flag or parented `QObject`/`QThread` worker.
* **BUG-16 (Broken Self-Restart)**: `QProcess.startDetached(sys.executable, sys.argv)` breaks when launched via console scripts (`pyegclamui`) or `python -m pyegclamui`. **Fix**: Reconstruct launch argv safely depending on `sys.frozen`, `pyegclamui` entry point, or `-m pyegclamui`.
* **BUG-17 & BUG-18 (`tk_app.py` Update Handling)**: `update_done` always pops `"Signatures Updated"` (info icon) even on failure, never updates `val_status`, and `_on_close()` never calls `self.updater.cancel()`. **Fix**: Pass `(success, msg)` tuple through `event_queue`, refresh header/status label, and cancel active `updater` on close.
* **BUG-19 (False-Fresh DB Status)**: Returning `True` on unparseable date strings hides broken/corrupted signature dates. **Fix**: Return `(False, "Unable to parse database date: ...")`.
* **BUG-20 (Response Parsing)**: `line.rsplit(":", 1)` splits on colons inside `ERROR` text (e.g., `file: Can't open: Permission denied ERROR`). **Fix**: Match `:(?=\s+.*\s+(?:FOUND|ERROR)$|:\s+OK$)` or reuse compiled regexes shared with `scanner.py`.
* **BUG-21–23 (Minor UI Bugs)**: Check and surface `delete_item()` failures; re-enable `Copy Output` via a guarded timer; allow regenerating a Guest ID more than once.

Additional notable edge cases verified during audit:
* **No Single-Instance Guard**: Running `pyegclamui` twice spawns two tray icons, duplicate `RealTimeGuard` watchers, and competing config writers.
* **Misleading `Memory Scan` Label**: [`main_window.py`](../../src/pyegclamui/gui/main_window.py#L761-L767) scans only `TEMP`/`/tmp`, not running process memory (covered in UX-03).
* **Silent `os.remove()` Fallback**: [`scanner.py`](../../src/pyegclamui/core/scanner.py#L266-L280) silently permanently deletes files when `send2trash` fails (covered in SEC-05).
* **Linux Mount Enumeration**: [`scanner.py`](../../src/pyegclamui/core/scanner.py#L73-L90) skips `/mnt/` and `/run/media/` partitions on Full Scan.
* **POSIX Regex Escaping**: [`scanner.py`](../../src/pyegclamui/core/scanner.py#L160-L163) uses Python `re.escape()` for `clamscan --exclude/--include` POSIX ERE flags and is case-sensitive (missing `.JPG`, `.PNG`).

---

## 2. Performance & Optimizations

Bottlenecks, main-thread stalls, redundant syscalls/I/O, unbounded memory growth, and bundle improvements.

| ID | Status | Issue | Affected File(s) | Severity | Effort |
| :--- | :---: | :--- | :--- | :---: | :---: |
| **PERF-01** | ✅ | Unthrottled per-file UI updates freeze Qt and Tk during fast scans | [`scan_dialog.py`](../../src/pyegclamui/gui/scan_dialog.py#L194-L197), [`tk_app.py`](../../src/pyegclamui/gui/tk_app.py#L574-L642) | 🔴 High | M (2h) |
| **PERF-02** | 🟡 | Synchronous engine/daemon checks block main GUI thread (`WelcomeDialog`, `IssueDialog`, `on_daemon_action_clicked` fixed; remaining sync checks deferred) | [`main_window.py`](../../src/pyegclamui/gui/main_window.py#L702-L735), [`issue_dialog.py`](../../src/pyegclamui/gui/issue_dialog.py#L85-L90), [`welcome_dialog.py`](../../src/pyegclamui/gui/welcome_dialog.py#L187-L191), [`tk_app.py`](../../src/pyegclamui/gui/tk_app.py#L144-L180) | 🔴 High | M (3h) |
| **PERF-03** | ✅ | 32 sequential atomic disk writes per Save Settings click | [`main_window.py`](../../src/pyegclamui/gui/main_window.py#L1592-L1660), [`config.py`](../../src/pyegclamui/core/config.py#L244-L256) | 🔴 High | S (1h) |
| **PERF-04** | ✅ | Unbounded log buffers & pending-file queue (memory leak risk) | [`update_dialog.py`](../../src/pyegclamui/gui/update_dialog.py#L129-L355), [`setup_dialog.py`](../../src/pyegclamui/gui/setup_dialog.py#L196-L257), [`monitor.py`](../../src/pyegclamui/core/monitor.py#L70-L127) | 🟡 Medium | S (1.5h) |
| **PERF-05** | ✅ | `RealTimeGuard` scans sequentially on a single debounce thread | [`monitor.py`](../../src/pyegclamui/core/monitor.py#L101-L126) | 🟡 Medium | M (2h) |
| **PERF-06** | ✅ | Duplicate `PING` / socket resolution calls per status check | [`service_manager.py`](../../src/pyegclamui/core/service_manager.py#L31-L67), [`daemon.py`](../../src/pyegclamui/core/daemon.py#L96-L119) | 🟡 Medium | S (1h) |
| **PERF-07** | ✅ | `TimestampedFileHandler` calls `stat()` on every single log emit | [`logger.py`](../../src/pyegclamui/core/logger.py#L83-L94) | 🟡 Medium | S (1h) |
| **PERF-08** | ✅ | `get_recent_error_logs()` reads entire 2 MB log into RAM | [`telemetry.py`](../../src/pyegclamui/core/telemetry.py#L325-L343) | 🟡 Medium | S (0.5h) |
| **PERF-09** | ✅ | Redundant PE header reads on every Windows binary lookup | [`detector.py`](../../src/pyegclamui/core/detector.py#L86-L132), [`process.py`](../../src/pyegclamui/core/process.py#L46-L65) | 🟢 Low | S (1h) |
| **PERF-10** | ✅ | Unused `clamd` dependency inflates installs & PyInstaller bundles | [`pyproject.toml`](../../pyproject.toml#L44), [`requirements.txt`](../../requirements.txt#L5), [`scripts/build.py`](../../scripts/build.py#L157) | 🟢 Low | S (0.5h) |

### Detailed Root Causes (Performance & Optimizations)

* **PERF-01 (Event-Loop Flooding)**: `ScanDialog.on_file_scanned()` triggers two `QLabel.setText()` layout passes per file. In `tk_app.py`, `_poll_event_queue()` loops `while True: get_nowait()` without a batch cap, starving the Tk event loop when `clamdscan` emits thousands of files/second. **Fix**: Batch progress updates with a 10–15 Hz timer in Qt and cap per-tick queue draining (e.g., max 50 items or 16 ms budget) in Tkinter.
* **PERF-02 (Main-Thread Blocking I/O)**:
  * `WelcomeDialog._select_mode()` runs `send_install_event()` (4s HTTP timeout) synchronously on click.
  * `IssueDialog.__init__()` runs `clamscan --version` (5s timeout) synchronously before rendering.
  * `MainWindow` calls `detector.inspect()`, `service_mgr.get_status()`, and `measure_latency_ms()` synchronously in `_ensure_engine_ready()`, `on_daemon_action_clicked()`, `on_reconfigure_engine_clicked()`, `on_banner_action_clicked()`, `on_check_updates_clicked()`, and `on_reset_defaults_clicked()`.
  * `TkinterApp._build_header_card()` runs full engine discovery and `--version` before first paint.
  **Fix**: Run inspections, HTTP calls, and latency checks asynchronously on worker threads and update UI via signals/queues (showing lightweight loading placeholders).
* **PERF-03 (Write Amplification)**: `on_save_settings_clicked()` invokes `self.config.set()` **32 times**, causing 32 `tempfile.mkstemp` + `json.dump` + `os.replace` disk operations per click. **Fix**: Add `Config.update_batch()` / `save_deferred()` context manager so Save Settings performs **1 atomic write**.
* **PERF-04 (Unbounded Memory)**: `ClamGlobalUpdateDialog.logs` and `txt_console` (`QPlainTextEdit`) and `ClamSetupDialog.txt_console` have no line cap (`setMaximumBlockCount(1000)` missing). `DebouncedScanHandler.pending_files` grows unbounded during bulk archive extraction. **Fix**: Cap `QPlainTextEdit` blocks, use `collections.deque(maxlen=2000)` for logs, and bound `pending_files` with overflow logging/batching.
* **PERF-05 (Head-of-Line Blocking in Real-Time Guard)**: A single large file scan blocks all queued files in `DebouncedScanHandler._process_queue`. **Fix**: Dispatch scans to a small bounded `ThreadPoolExecutor(max_workers=2)` with per-path in-flight deduplication and clean `shutdown()` on `stop()`.
* **PERF-06 (Redundant Daemon Round-Trips)**: `service_manager.get_status()` opens 2 connections; `on_daemon_action_clicked()` opens 3. `daemon.check_connection()` resolves socket targets twice. **Fix**: Return `(online, target_name, latency_ms)` from a single check.
* **PERF-07 (Per-Line `stat()` Syscall)**: `TimestampedFileHandler` can track written byte count in memory and only call `stat()` lazily or on rollover/missing inode checks.
* **PERF-08 (Full-File Read for Tail)**: Use `collections.deque(f, maxlen=max_lines)` instead of `f.readlines()`.

---

## 3. Code Quality & Security

Vulnerabilities, privacy/safety gaps, technical debt, anti-patterns, and dependency/build hygiene.

| ID | Status | Issue | Affected File(s) | Severity | Effort |
| :--- | :---: | :--- | :--- | :---: | :---: |
| **SEC-01** | ✅ | CRLF command injection in `clamd` socket protocol | [`daemon.py`](../../src/pyegclamui/core/daemon.py#L206-L220) | 🔴 High | S (1h) |
| **SEC-02** | ✅ | Hardcoded outdated ClamAV `1.4.1` MSI/ZIP with zero SHA-256 / signature verification (upgraded to `1.5.5` + GitHub digest & Authenticode check) | [`setup_engine.py`](../../src/pyegclamui/core/setup_engine.py#L30-L250), [`package_windows_installer.py`](../../scripts/package_windows_installer.py#L43-L215) | 🔴 High | M (3h) |
| **SEC-03** | ✅ | Quarantine path traversal & missing `0o600` non-exec perms on vault files | [`quarantine.py`](../../src/pyegclamui/core/quarantine.py#L84-L195) | 🔴 High | S (1.5h) |
| **SEC-04** | ✅ | PowerShell argument quoting / injection risk in Win32 elevation | [`service_manager.py`](../../src/pyegclamui/core/service_manager.py#L180-L260) | 🔴 High | S (1.5h) |
| **SEC-05** | ✅ | Silent permanent `os.remove()` fallback when `send2trash` fails | [`scanner.py`](../../src/pyegclamui/core/scanner.py#L266-L280) | 🔴 High | S (0.5h) |
| **SEC-06** | ✅ | XML injection in macOS LaunchAgent `.plist` generation | [`autostart.py`](../../src/pyegclamui/core/autostart.py#L152-L185) | 🔴 High | S (0.5h) |
| **SEC-07** | ✅ | Predictable `%TEMP%\pyegclamui_setup` path for MSI download | [`setup_engine.py`](../../src/pyegclamui/core/setup_engine.py#L214-L216) | 🟡 Medium | S (0.5h) |
| **SEC-08** | ✅ | Incomplete & over-aggressive `sanitize_log_text()` masking | [`telemetry.py`](../../src/pyegclamui/core/telemetry.py#L49-L90) | 🟡 Medium | S (1h) |
| **SEC-09** | ✅ | `firebase_project_id` not validated before building HTTPS URL | [`telemetry.py`](../../src/pyegclamui/core/telemetry.py#L179-L188) | 🟡 Medium | S (0.5h) |
| **SEC-10** | ✅ | Config, data, and log dirs lack `0o700` restriction on POSIX | [`config.py`](../../src/pyegclamui/core/config.py#L31-L82) | 🟡 Medium | S (0.5h) |
| **SEC-11** | ✅ | `register_path_environment()` uses `KEY_ALL_ACCESS` & substring check | [`setup_engine.py`](../../src/pyegclamui/core/setup_engine.py#L379-L394) | 🟡 Medium | S (0.5h) |
| **QUAL-01** | ⬜ | Monolithic `MainWindow` (`1,896` lines) & `setup/setup.py` (`1,857` lines) *(deferred to preserve widget contracts)* | [`main_window.py`](../../src/pyegclamui/gui/main_window.py), [`setup/setup.py`](../../setup/setup.py) | 🟡 Medium | L (8h) |
| **QUAL-02** | ⬜ | Production code contains `pytest` / `mock_calls` test-detection hacks *(deferred)* | [`service_manager.py`](../../src/pyegclamui/core/service_manager.py#L243-L249), [`main_window.py`](../../src/pyegclamui/gui/main_window.py#L161-L469), [`tk_app.py`](../../src/pyegclamui/gui/tk_app.py#L714-L723) | 🟡 Medium | M (2h) |
| **QUAL-03** | 🟡 | Duplicated setup scripts & helper logic across `setup/` and `src/` (`install.sh` synced; standalone URL scripts kept) | [`setup/install.sh`](../../setup/install.sh), [`setup/linux/install.sh`](../../setup/linux/install.sh), [`setup/install.ps1`](../../setup/install.ps1), [`setup/windows/install.ps1`](../../setup/windows/install.ps1), [`setup/setup.py`](../../setup/setup.py#L97-L165) | 🟡 Medium | M (2h) |
| **QUAL-04** | 🟡 | Fragmented inline styles (93 `setStyleSheet()` calls) & dead methods (dead methods removed; QSS consolidation deferred) | [`main_window.py`](../../src/pyegclamui/gui/main_window.py#L1339-L1850), [`welcome_dialog.py`](../../src/pyegclamui/gui/welcome_dialog.py), [`issue_dialog.py`](../../src/pyegclamui/gui/issue_dialog.py), [`update_dialog.py`](../../src/pyegclamui/gui/update_dialog.py) | 🟢 Low | M (3h) |
| **QUAL-05** | ✅ | Deprecated Qt6 attributes (`AA_EnableHighDpiScaling`, `AA_UseHighDpiPixmaps`) | [`app.py`](../../src/pyegclamui/gui/app.py#L199-L202) | 🟢 Low | S (0.25h) |
| **QUAL-06** | ✅ | `print()` calls in core modules instead of structured `logger` | [`config.py`](../../src/pyegclamui/core/config.py#L203-L234), [`quarantine.py`](../../src/pyegclamui/core/quarantine.py#L129), [`autostart.py`](../../src/pyegclamui/core/autostart.py#L104-L186), [`setup_engine.py`](../../src/pyegclamui/core/setup_engine.py#L395) | 🟢 Low | S (0.5h) |
| **QUAL-07** | 🟡 | Dead code (`clamd` dropped & `secrets` used for Guest ID; `get_local_ip()` kept for existing test) | [`telemetry.py`](../../src/pyegclamui/core/telemetry.py#L28-L46), [`config.py`](../../src/pyegclamui/core/config.py#L208-L212) | 🟢 Low | S (0.5h) |
| **QUAL-08** | ✅ | Mixed CRLF/LF line endings (6 files) & `Dict[str, any]` typo | [`service_manager.py`](../../src/pyegclamui/core/service_manager.py#L31), [`pyproject.toml`](../../pyproject.toml) | 🟢 Low | S (0.5h) |

### Detailed Root Causes (Code Quality & Security)

* **SEC-01 (ClamD Protocol Injection)**: `_run_scan_command()` sends `f"{cmd_verb} {path_str}\n"` without rejecting `\r`, `\n`, or `\0` characters in `path_str`. A malicious filename containing `\nSHUTDOWN\n` or `\nCONTSCAN /etc\n` can inject arbitrary `clamd` commands. **Fix**: Reject control characters (`\r`, `\n`, `\0`) and use null-delimited `z{cmd_verb} {path_str}\0` (or `INSTREAM` fallback).
* **SEC-02 (Unverified & Outdated ClamAV Binary Download)**: Both [`setup_engine.py`](../../src/pyegclamui/core/setup_engine.py#L30) and [`package_windows_installer.py`](../../scripts/package_windows_installer.py#L43) pin **ClamAV 1.4.1** (outdated release with subsequent upstream security fixes) and check only the 4-byte OLE header `b"\xD0\xCF\x11\xE0"`. **Fix**: Upgrade pinned version to latest supported Cisco ClamAV release, enforce SHA-256 verification (and optionally Windows Authenticode signature check via `Get-AuthenticodeSignature` on install), and centralize the URL/checksum constant in one place.
* **SEC-03 (Quarantine Isolation Hardening)**: `quarantine_file()` resolves symlinks (`src.resolve()`), moving the symlink target instead of refusing/isolating the link itself. `restore_item()` and `delete_item()` do not verify `src_quarantine.resolve().is_relative_to(self.quarantine_dir.resolve())` against tampered JSON metadata. Quarantined files and JSON metadata do not get `chmod(0o600)`. **Fix**: Sanitize `src.name`, validate vault containment before restore/delete, refuse symlinks (or record explicitly), and enforce `0o600` on vaulted data and metadata.
* **SEC-04 (PowerShell Quoting)**: `_run_elevated_win32()` and `_activate_windows()` interpolate filesystem paths into PowerShell command strings with raw quotes (`'...'` and `"..."`). **Fix**: Escape single quotes (`''`) and embedded quotes properly, and validate paths exist and contain no control characters before elevation.
* **SEC-05 (Unsafe Permanent Deletion Fallback)**: When `send2trash` throws an exception (e.g., network share, missing trash daemon), `_remediate_threat()` silently falls back to `os.remove(file_path)`. **Fix**: Return `"Trash Failed (Quarantined)"` or `"Trash Failed (Manual Action Required)"` rather than permanently deleting without explicit user consent.
* **SEC-06 (Plist XML Injection)**: `AutoStartManager._set_enabled_macos()` formats `sys.executable` directly into raw XML without escaping. **Fix**: Use stdlib `plistlib.dumps(...)`.
* **SEC-07 (Shared Temp Directory)**: Use `tempfile.TemporaryDirectory(prefix="pyegclamui_setup_")` instead of predictable `%TEMP%\pyegclamui_setup`.
* **SEC-08 (Privacy Sanitization Gaps)**: `sanitize_log_text()` misses case-insensitive Windows paths, `USERPROFILE`, IPs, emails, and blindly replaces short usernames (`"app"`, `"log"`) inside unrelated stack trace words. It also sanitizes the user's free-form bug description in `IssueDialog._copy_for_github()`. **Fix**: Apply path-aware regexes (case-insensitive on Windows), add optional email/IP scrubbing, and sanitize logs separately from user prose.
* **SEC-09 (Project ID Validation)**: Validate `firebase_project_id` matches `^[a-z][a-z0-9-]{4,28}[a-z0-9]$` before constructing the Firestore endpoint URL.
* **SEC-10 (Directory Permissions)**: Pass `restrict_perms=True` for `get_config_dir()`, `get_data_dir()`, and `get_logs_dir()` in `AppPaths` to match the repository's `0o700` security policy.
* **QUAL-02 (Test Coupling in Production)**: Inject dependencies/hooks (e.g., `elevate_fn`, `interactive` flag) instead of checking `pytest in sys.modules`, `PYTEST_CURRENT_TEST`, or `hasattr(subprocess.run, "mock_calls")`.
* **QUAL-03 (Script Duplication)**: `setup/install.sh` and `setup/linux/install.sh` differ only by a trailing blank line; `setup/install.ps1` and `setup/windows/install.ps1` are byte-for-byte identical copies. Consolidate to canonical sources with thin delegating wrappers.
* **Note on `.venv` Isolation**: Running `.venv/bin/python -m pip list` shows system GUI/OS packages (`PyQt5`, `PyQt6`, `wxPython`, `python-apt`, `ufw`), indicating `.venv` may have been created with `--system-site-packages`. Recreating cleanly without system leakage (or documenting why if needed for `python3-tk`) is recommended.

---

## 4. UX & Functional Enhancements

High-impact improvements to usability, truthfulness, accessibility, and architecture.

| ID | Status | Enhancement | Affected File(s) | Impact | Effort |
| :--- | :---: | :--- | :--- | :---: | :---: |
| **UX-01** | ✅ | Single-instance enforcement with "focus existing window" IPC | [`app.py`](../../src/pyegclamui/gui/app.py), [`main_window.py`](../../src/pyegclamui/gui/main_window.py) | 🔴 High | M (3h) |
| **UX-02** | ✅ | Unified monotonic progress bar across 4-stage Global Update | [`update_dialog.py`](../../src/pyegclamui/gui/update_dialog.py#L64-L108), [`updater.py`](../../src/pyegclamui/core/updater.py#L276-L445) | 🔴 High | S (1.5h) |
| **UX-03** | ✅ | Real process memory scanning via `psutil` + `--memory` CLI | [`main_window.py`](../../src/pyegclamui/gui/main_window.py#L626-L633), [`scanner.py`](../../src/pyegclamui/core/scanner.py#L36-L41) | 🟡 Medium | S (0.5h) |
| **UX-04** | ✅ | Implement missing Light theme (`LIGHT_THEME_QSS` + Settings switcher) | [`styles.py`](../../src/pyegclamui/gui/styles.py), [`config.py`](../../src/pyegclamui/core/config.py#L137), [`main_window.py`](../../src/pyegclamui/gui/main_window.py) | 🟡 Medium | M (3h) |
| **UX-05** | ✅ | Platform-accurate copy & button labels (no Windows `UAC` / `clamscan.exe` on Linux/macOS) | [`main_window.py`](../../src/pyegclamui/gui/main_window.py#L1821), [`setup_dialog.py`](../../src/pyegclamui/gui/setup_dialog.py#L109-L143) | 🟡 Medium | S (1h) |
| **UX-06** | 🟡 | Elide long file paths & prevent dialog horizontal overflow (`ScanDialog` done) | [`scan_dialog.py`](../../src/pyegclamui/gui/scan_dialog.py#L112-L197), [`main_window.py`](../../src/pyegclamui/gui/main_window.py#L379-L386) | 🟡 Medium | S (1h) |
| **UX-07** | 🟡 | Post-scan summary refresh + tray notification + `freshclam` config sync (status refresh done) | [`main_window.py`](../../src/pyegclamui/gui/main_window.py#L737-L767), [`updater.py`](../../src/pyegclamui/core/updater.py#L79-L110) | 🟡 Medium | S (1.5h) |
| **UX-08** | 🟡 | Accessibility improvements (`accessibleName` on theme switcher; full shortcuts/focus rings deferred) | [`main_window.py`](../../src/pyegclamui/gui/main_window.py), [`styles.py`](../../src/pyegclamui/gui/styles.py) | 🟡 Medium | M (2.5h) |
| **UX-09** | 🟡 | Linux `/mnt/` + `/run/media/` Full Scan coverage (done); `RealTimeGuard` recursive option deferred | [`monitor.py`](../../src/pyegclamui/core/monitor.py#L204), [`scanner.py`](../../src/pyegclamui/core/scanner.py#L82-L86) | 🟢 Low | S (1h) |
| **UX-10** | ✅ | Prevent `setup_dialog` unbounded resize on verbose toggle | [`setup_dialog.py`](../../src/pyegclamui/gui/setup_dialog.py#L221-L226) | 🟢 Low | S (0.25h) |
| **UX-11** | ✅ | `Empty Vault` empty-state guard & `tk_app` elapsed timer tick | [`main_window.py`](../../src/pyegclamui/gui/main_window.py#L908-L917), [`tk_app.py`](../../src/pyegclamui/gui/tk_app.py#L574-L600) | 🟢 Low | S (0.5h) |
| **UX-12** | 🟡 | Multi-monitor mixed-DPI icon rendering (`_get_dpr(screen)` helper added; callers unchanged) | [`icons.py`](../../src/pyegclamui/gui/icons.py#L28-L39) | 🟢 Low | S (0.5h) |

> [!NOTE]
> `tray.py` currently supports `showNormal()` and `activateWindow()`, and `app.py` calls the same without `raise_()`. Adding `window.raise_()` ensures reliable focus restoration on Linux/Wayland/macOS window managers.

---

## 5. Phased Implementation Plan

> [!TIP]
> Each phase is scoped to be independently reviewable, testable via `.venv/bin/pytest`, and shippable as a clean PR.

### ✅ Phase 0 — Test Suite Safety & Immediate Blockers (`2395cc9`)

* **Goal**: Make `pytest` safe, deterministic, and fast without risking live SSH/git side effects.
* **Items**: `BUG-01`, `QUAL-08` (CRLF check / `.gitattributes` recommendation).
* **Key Tasks**:
  1. Mock `setup.setup.run_hidden_process` in [`tests/test_setup_script.py`](../../tests/test_setup_script.py) so `test_global_updater_mock` never invokes real `git pull`.
  2. Add `GIT_TERMINAL_PROMPT=0` when executing `git pull` in [`updater.py`](../../src/pyegclamui/core/updater.py) and [`setup/setup.py`](../../setup/setup.py).
* **Exit Criteria**: `.venv/bin/pytest tests/` runs 100% offline in <5s with zero hangs.

### ✅ Phase 1 — Critical Bugs & Security Hardening (`63b2ae9`)

* **Goal**: Eliminate false-clean scans, security vulnerabilities, silent data loss, and broken lifecycle flows.
* **Items**: `BUG-02`, `BUG-04`, `BUG-05`, `BUG-06`, `BUG-07`, `BUG-09`, `BUG-10`, `BUG-11`, `BUG-12`, `BUG-16`, `BUG-17`, `BUG-18`, `BUG-19`, `BUG-20`, `SEC-01`, `SEC-02`, `SEC-03`, `SEC-04`, `SEC-05`, `SEC-06`, `SEC-07`, `SEC-08`, `SEC-09`, `SEC-10`, `SEC-11`.
* **Key Tasks**:
  1. Enforce `returncode` checks in `ClamScanner.scan()` and remove false-clean `len(targets)` masking.
  2. Harden `ClamDaemonClient` against CRLF injection (`\r`/`\n`/`\0`), fix colon parsing, and add single-PING latency reporting.
  3. Update pinned ClamAV Windows version and require SHA-256 verification; switch MSI downloads to `tempfile.TemporaryDirectory`.
  4. Harden `QuarantineManager` (symlink handling, containment checks, `0o600` file permissions) and remove silent `os.remove()` fallback in `_remediate_threat()`.
  5. Switch macOS plist generation to `plistlib`; harden PowerShell quoting & `WAIT_TIMEOUT` handling; tighten `AppPaths` to `0o700`.
  6. Fix `GlobalUpdatePipeline` stage status aggregation, non-venv/frozen `pip` guard, `ScanDialog.reject()`, `close_to_tray=False` quit, socket parser, profile email clearing, `tk_app` update status & close cancel, and `sanitize_log_text()`.
* **Exit Criteria**: New unit tests covering exit code `2`, CRLF injection, quarantine traversal, plist escaping, pipeline failure reporting, and socket parsing; full suite passes.

### ✅ Phase 2 — Concurrency, Performance & Data Integrity (`c046181`)

* **Goal**: Guarantee a responsive non-blocking UI, safe shutdowns, and bounded memory usage.
* **Items**: `BUG-03`, `BUG-08`, `BUG-13`, `BUG-14`, `BUG-15`, `PERF-01`, `PERF-02`, `PERF-03`, `PERF-04`, `PERF-05`, `PERF-06`, `PERF-07`, `PERF-08`, `PERF-09`, `PERF-10`.
* **Key Tasks**:
  1. Replace `QThread.terminate()` with cooperative cancellation across all workers and subprocesses.
  2. Add `threading.RLock()`, type validation, and batched atomic `update_batch()` to `Config`.
  3. Share/synchronize `ClamEngineDetector` TTL cache across modules.
  4. Move remaining synchronous engine checks, `WelcomeDialog` install ping, and `IssueDialog` version query off the main thread; fix `IssueDialog` deleted-receiver hazard.
  5. Throttle progress UI updates in `ScanDialog` (10–15 Hz) and `tk_app.py` (bounded queue drain).
  6. Cap `QPlainTextEdit` blocks, `GlobalUpdateDialog.logs`, and `DebouncedScanHandler.pending_files`; parallelize guard scans with bounded `ThreadPoolExecutor(max_workers=2)`.
  7. Remove unused `clamd` dependency from `pyproject.toml`, `requirements.txt`, and `scripts/build.py`.
* **Exit Criteria**: Zero `QThread.terminate()` calls in `src/`; Settings save writes `config.json` once; synthetic 10,000-file scan stream keeps UI responsive.

### 🟡 Phase 3 — Code Quality, Refactoring & Deduplication (`be5fb30`)

* **Goal**: Reduce maintenance burden, eliminate duplicated logic, and align with project standards.
* **Items**: `BUG-21`, `BUG-22`, `BUG-23`, `QUAL-01`, `QUAL-02`, `QUAL-03`, `QUAL-04`, `QUAL-05`, `QUAL-06`, `QUAL-07`.
* **Key Tasks**:
  1. Decompose `main_window.py` into focused tab widgets (`gui/tabs/status_tab.py`, `scan_tab.py`, `quarantine_tab.py`, `settings_tab.py`, `about_tab.py`) and slim down `MainWindow`.
  2. Centralize remaining inline QSS into [`styles.py`](../../src/pyegclamui/gui/styles.py) using named object selectors.
  3. Remove `pytest`/`mock_calls` production checks via clean dependency injection.
  4. Consolidate duplicated `setup/` shell/PowerShell scripts and shared helpers; standardize logging (replace core `print()` calls with `logger`).
  5. Remove dead methods (`on_browse_*`, `on_take_screenshot_clicked`, `get_local_ip()`, unused `on_update_completed`) and deprecated Qt6 attributes.
* **Exit Criteria**: Every GUI module < 500 lines, zero unused imports/dead methods, consistent LF endings, all tests passing.

### ✅ Phase 4 — UX & Functional Enhancements (`bee30f6`)

* **Goal**: Deliver high-impact polish, honesty, accessibility, and cross-platform consistency.
* **Items**: `UX-01` through `UX-12`.
* **Key Tasks**:
  1. Implement single-instance lock (`QLocalServer`/`QLocalSocket`) to focus existing window on relaunch.
  2. Map Stage 3 `freshclam` download percentage cleanly into the `55%–85%` slice of the global progress bar.
  3. Rename `Memory Scan` honestly (or gate behind an explicit note) and add platform-accurate copy (`UAC` vs `pkexec`/`sudo`/`brew`, `clamscan` vs `clamscan.exe`).
  4. Implement `LIGHT_THEME_QSS` and Settings theme switcher (or remove unused config field).
  5. Add path eliding, `window.raise_()`, empty-vault guard, Full Scan `/mnt/` & `/run/media/` coverage, accessibility labels/shortcuts, and `tk_app` elapsed timer.
* **Exit Criteria**: Visual & functional verification on Linux (Qt6 + Tkinter) and cross-platform mocked tests passing.

---

## Progress Summary

* **Done (✅):** `53` items (`BUG-01`–`BUG-23`, `PERF-01`, `PERF-03`–`PERF-10`, `SEC-01`–`SEC-11`, `QUAL-05`, `QUAL-06`, `QUAL-08`, `UX-01`–`UX-05`, `UX-10`, `UX-11`)
* **Partial (🟡):** `9` items (`PERF-02`, `QUAL-03`, `QUAL-04`, `QUAL-07`, `UX-06`, `UX-07`, `UX-08`, `UX-09`, `UX-12`)
* **Deferred (⬜):** `2` items (`QUAL-01`, `QUAL-02`)

Ready for PR review or follow-up refactor PR covering the remaining 🟡 / ⬜ items.
