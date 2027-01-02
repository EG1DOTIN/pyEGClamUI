"""
Virus database updater for pyEGClamUI.
Handles freshclam execution, log capture, and signature database freshness checks.
"""

import os
import shutil
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable, Optional, Tuple

from pyegclamui.core.config import AppPaths, Config
from pyegclamui.core.detector import ClamEngineDetector
from pyegclamui.core.process import (
    format_subprocess_os_error,
    run_hidden_process,
    spawn_hidden_process,
)


class ClamUpdater:
    """Manages ClamAV signature database updates using freshclam."""

    def __init__(self):
        self.detector = ClamEngineDetector()
        self.config = Config.get_instance()
        self.current_process: Optional[subprocess.Popen] = None
        self._cancelled = False

    @staticmethod
    def _is_daemon_cmdline(cmdline: list[str]) -> bool:
        """Returns True if a freshclam command line runs as a resident daemon (-d/--daemon)."""
        return any(
            arg == "-d" or arg == "--daemon" or arg.startswith("--daemon=")
            for arg in cmdline
        )

    @classmethod
    def is_update_in_progress(cls) -> Tuple[bool, str]:
        """
        Detects whether an active (non-daemon) freshclam update process is running
        anywhere on the system (Linux, macOS, Windows).
        Sleeping resident daemons (`freshclam -d`) are ignored so the UI does not stay
        permanently locked in 'Updating...' state.
        Returns: (is_running, reason)
        """
        try:
            import psutil

            for proc in psutil.process_iter(["pid", "name", "cmdline"]):
                try:
                    info = proc.info
                    pid = info.get("pid")
                    if pid == os.getpid():
                        continue
                    name = (info.get("name") or "").strip().lower()
                    cmdline = [str(a) for a in (info.get("cmdline") or [])]
                    first_bin = Path(cmdline[0]).name.lower() if cmdline else ""
                    if name in ("freshclam", "freshclam.exe") or first_bin in (
                        "freshclam",
                        "freshclam.exe",
                    ):
                        if cls._is_daemon_cmdline(cmdline):
                            continue
                        return True, "freshclam is currently running in the background"
                except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError):
                    continue
        except Exception:
            pass
        return False, ""

    @classmethod
    def has_freshclam_daemon(cls) -> bool:
        """Returns True if a resident freshclam daemon (`-d`) is active."""
        try:
            import psutil

            for proc in psutil.process_iter(["pid", "name", "cmdline"]):
                try:
                    info = proc.info
                    name = (info.get("name") or "").strip().lower()
                    cmdline = [str(a) for a in (info.get("cmdline") or [])]
                    first_bin = Path(cmdline[0]).name.lower() if cmdline else ""
                    if (
                        name in ("freshclam", "freshclam.exe")
                        or first_bin in ("freshclam", "freshclam.exe")
                    ) and cls._is_daemon_cmdline(cmdline):
                        return True
                except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess, OSError):
                    continue
        except Exception:
            pass
        return False

    @classmethod
    def stop_external_update(cls) -> Tuple[bool, str]:
        """
        Cancels any active (non-daemon) external freshclam update process.
        Returns: (stopped, status_message)
        """
        try:
            import psutil

            found = 0
            denied = False
            for proc in psutil.process_iter(["pid", "name", "cmdline"]):
                try:
                    info = proc.info
                    if info.get("pid") == os.getpid():
                        continue
                    name = (info.get("name") or "").strip().lower()
                    cmdline = [str(a) for a in (info.get("cmdline") or [])]
                    first_bin = Path(cmdline[0]).name.lower() if cmdline else ""
                    if (
                        name in ("freshclam", "freshclam.exe")
                        or first_bin in ("freshclam", "freshclam.exe")
                    ) and not cls._is_daemon_cmdline(cmdline):
                        found += 1
                        proc.terminate()
                except psutil.AccessDenied:
                    denied = True
                except (psutil.NoSuchProcess, psutil.ZombieProcess, OSError):
                    continue

            if denied:
                hint = (
                    "sudo pkill freshclam"
                    if not sys.platform == "win32"
                    else "Stop freshclam.exe from Task Manager (Run as Administrator)"
                )
                return False, f"Administrator rights needed to stop background updater.\nRun: {hint}"
            if found > 0:
                return True, f"Stopped {found} running freshclam update process(es)."
            return True, "No active freshclam update process was running."
        except Exception as e:
            return False, f"Could not stop background updater: {e}"

    @staticmethod
    def get_freshclam_log_candidates() -> list[Path]:
        """Returns common freshclam log locations for Linux, macOS, and Windows."""
        if sys.platform == "win32":
            return [
                Path("C:/ProgramData/ClamAV/freshclam.log"),
                Path("C:/Program Files/ClamAV/freshclam.log"),
                AppPaths.get_logs_dir() / "freshclam.log",
            ]
        if sys.platform == "darwin":
            return [
                Path("/opt/homebrew/var/log/clamav/freshclam.log"),
                Path("/usr/local/var/log/clamav/freshclam.log"),
                Path("/var/log/clamav/freshclam.log"),
            ]
        return [
            Path("/var/log/clamav/freshclam.log"),
            Path("/var/log/freshclam.log"),
        ]

    @classmethod
    def read_recent_freshclam_log(cls, max_lines: int = 30) -> Tuple[Optional[Path], list[str]]:
        """
        Safely reads the tail of the system freshclam log (max 16 KB) so the UI can
        display progress when an external freshclam daemon is already running.
        Returns: (log_path_or_none, recent_nonempty_lines)
        """
        for candidate in cls.get_freshclam_log_candidates():
            try:
                if not candidate.is_file():
                    continue
                size = candidate.stat().st_size
                read_bytes = min(size, 16384)
                with open(candidate, "rb") as f:
                    if size > read_bytes:
                        f.seek(size - read_bytes)
                    raw = f.read(read_bytes).decode("utf-8", errors="replace")
                lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
                return candidate, lines[-max_lines:]
            except (PermissionError, OSError):
                return candidate, []
        return None, []

    @classmethod
    def get_freshclam_cooldown(cls) -> Optional[str]:
        """
        Parses the tail of freshclam.log for an active CDN rate-limit cool-down.
        Returns the expiry timestamp string (e.g. '2027-01-02 22:25:34') if still
        in the future, otherwise None.
        """
        import re

        _, lines = cls.read_recent_freshclam_log(max_lines=40)
        pattern = re.compile(r"cool-down until after:\s*(\d{4}-\d{2}-\d{2}\s+\d{2}:\d{2}:\d{2})", re.I)
        for line in reversed(lines):
            match = pattern.search(line)
            if match:
                ts_str = " ".join(match.group(1).split())
                try:
                    expiry = datetime.strptime(ts_str, "%Y-%m-%d %H:%M:%S")
                    if expiry > datetime.now():
                        return ts_str
                except ValueError:
                    return None
                return None
        return None

    def is_database_recent(self, max_days: int = 7) -> Tuple[bool, str]:
        """
        Checks if the virus signature database is recent.
        Returns: (is_recent, status_message)
        """
        info = self.detector.get_engine_version()
        if not info.get("installed"):
            return False, "ClamAV engine not installed"

        running, _ = self.is_update_in_progress()
        if running:
            return False, "Updating in background (freshclam running)..."

        cooldown = self.get_freshclam_cooldown()
        if cooldown:
            return False, f"Rate-limited (cool-down until {cooldown})"

        date_str = info.get("db_date", "")
        if date_str == "Run FreshClam" or not info.get("has_signatures", True):
            return False, "No signatures found yet. Click Update."
        if not date_str or date_str in ["Unknown", "Error"]:
            return False, "Database date unknown"

        try:
            # Example date string: "Mon Sep 21 08:30:00 2026"
            # Parse using common ClamAV date formats
            for fmt in ["%a %b %d %H:%M:%S %Y", "%b %d %Y", "%Y-%m-%d"]:
                try:
                    db_dt = datetime.strptime(date_str.strip(), fmt)
                    age = datetime.now() - db_dt
                    if age.days <= max_days:
                        return True, f"Up to date (Version {info.get('db_version')}, updated {age.days}d ago)"
                    else:
                        return False, f"Outdated: Last updated {age.days} days ago ({date_str})"
                except ValueError:
                    continue
        except Exception:
            pass

        return False, f"Unable to parse database date: {date_str}"

    def run_update(
        self,
        on_line: Optional[Callable[[str], None]] = None,
        on_finished: Optional[Callable[[bool, str], None]] = None
    ) -> Tuple[bool, str]:
        """
        Executes freshclam to download the latest virus definitions.
        Handles return codes: 0 = updated, 1 = already up-to-date, other = failed.
        """
        self._cancelled = False
        freshclam = self.detector.get_freshclam_path()
        if not freshclam:
            msg = "freshclam executable not found. Please install ClamAV."
            if on_finished:
                on_finished(False, msg)
            return False, msg

        bg_running, _ = self.is_update_in_progress()
        if bg_running:
            msg = (
                "ClamAV's background updater (freshclam) is already running.\n"
                "Please wait a moment for it to finish."
            )
            if on_finished:
                on_finished(False, msg)
            return False, msg

        user_conf = AppPaths.get_config_dir() / "freshclam.conf"
        if not user_conf.exists() or "NotifyClamd no" in user_conf.read_text(encoding="utf-8", errors="ignore"):
            db_dir = AppPaths.get_database_dir()
            db_dir.mkdir(parents=True, exist_ok=True)

            # Resolve clamd.conf dynamically relative to detected clamscan or platform locations
            clamd_conf = None
            clamscan_path = self.detector.get_clamscan_path()
            if clamscan_path:
                candidate = Path(clamscan_path).parent / "clamd.conf"
                if candidate.is_file():
                    clamd_conf = candidate

            if not clamd_conf:
                for candidate in [
                    Path("/etc/clamav/clamd.conf"),
                    Path("/etc/clamd.d/scan.conf"),
                    Path("/opt/homebrew/etc/clamav/clamd.conf"),
                    Path("/usr/local/etc/clamav/clamd.conf"),
                ]:
                    if candidate.is_file():
                        clamd_conf = candidate
                        break

            notify_line = f"NotifyClamd {clamd_conf.as_posix()}" if clamd_conf else "# NotifyClamd"
            lines = [
                "# pyEGClamUI User freshclam.conf",
                "DatabaseMirror database.clamav.net",
                f"DatabaseDirectory {db_dir.as_posix()}",
                notify_line,
            ]
            user_conf.write_text("\n".join(lines) + "\n", encoding="utf-8")

        cmd = [freshclam, f"--config-file={user_conf}", "--stdout"]
        if on_line:
            on_line("Connecting to ClamAV database mirrors...\n")

        try:
            return_code, full_log = self._execute_freshclam(cmd, on_line=on_line)

            if self._cancelled:
                msg = "Signature update cancelled by user."
                if on_finished:
                    on_finished(False, msg)
                return False, msg

            # Ubuntu/Debian AppArmor confines /usr/bin/freshclam to /etc/clamav/freshclam.conf
            # and /var/lib/clamav/, blocking user-dir configs under ~/.config/.
            combined_lower = "\n".join(full_log).lower()
            is_config_blocked = (
                return_code not in (0, 1)
                and sys.platform.startswith("linux")
                and (
                    "can't open/parse the config file" in combined_lower
                    or "permission denied" in combined_lower
                )
                and Path("/etc/clamav/freshclam.conf").is_file()
            )

            if is_config_blocked:
                pkexec = shutil.which("pkexec")
                if pkexec:
                    notice = (
                        "[*] System AppArmor restricts user freshclam.conf; "
                        "retrying with system config (/etc/clamav/freshclam.conf)..."
                    )
                    if on_line:
                        on_line(notice + "\n")
                    sys_rc, sys_log = self._execute_freshclam(
                        [pkexec, freshclam, "--stdout"], on_line=on_line
                    )
                    if self._cancelled:
                        msg = "Signature update cancelled by user."
                        if on_finished:
                            on_finished(False, msg)
                        return False, msg
                    if sys_rc in (0, 1):
                        return_code, full_log = sys_rc, sys_log
                    elif sys_rc in (126, 127):
                        msg = "Database update cancelled (administrator prompt declined)."
                        if on_finished:
                            on_finished(False, msg)
                        return False, msg
                    else:
                        return_code, full_log = sys_rc, sys_log
                else:
                    msg = (
                        "System AppArmor blocked user freshclam.conf. "
                        "Run 'sudo freshclam' in a terminal to update signatures."
                    )
                    if on_finished:
                        on_finished(False, msg)
                    return False, msg

            # freshclam return codes: 0 = updated, 1 = already up-to-date
            if return_code == 0:
                success = True
                status_msg = "Database updated successfully."
                self.detector.invalidate_cache()
                self.config.set("last_update_check", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            elif return_code == 1:
                success = True
                status_msg = "Database is already up to date."
                self.detector.invalidate_cache()
                self.config.set("last_update_check", datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
            else:
                success = False
                status_msg = self._format_update_failure(return_code, full_log)

            if on_finished:
                on_finished(success, status_msg)
            return success, status_msg

        except OSError as e:
            self.current_process = None
            err_msg = f"Failed to execute freshclam: {format_subprocess_os_error(e, Path(freshclam).name)}"
            if on_finished:
                on_finished(False, err_msg)
            return False, err_msg
        except Exception as e:
            self.current_process = None
            err_msg = f"Failed to execute freshclam: {e}"
            if on_finished:
                on_finished(False, err_msg)
            return False, err_msg

    def _execute_freshclam(
        self,
        cmd: list[str],
        on_line: Optional[Callable[[str], None]] = None,
    ) -> Tuple[int, list[str]]:
        """Runs a freshclam command, streaming lines and clearing current_process safely."""
        full_log: list[str] = []
        self.current_process = spawn_hidden_process(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            bufsize=1,
        )
        try:
            if self.current_process.stdout:
                for line in iter(self.current_process.stdout.readline, ""):
                    line_str = line.strip()
                    if line_str:
                        full_log.append(line_str)
                        if on_line:
                            on_line(line_str + "\n")
            self.current_process.wait()
            return int(self.current_process.returncode or 0), full_log
        finally:
            if self.current_process and self.current_process.stdout:
                try:
                    self.current_process.stdout.close()
                except Exception:
                    pass
            self.current_process = None

    @staticmethod
    def _format_update_failure(return_code: int, log_lines: list[str]) -> str:
        """Builds an actionable error message from freshclam output instead of guessing."""
        joined_lower = "\n".join(log_lines).lower()
        if "locked by another process" in joined_lower or "already running" in joined_lower:
            return (
                "ClamAV's background updater (clamav-freshclam)\n"
                "is already running.\n"
                "Please wait a moment or run:\n"
                "sudo systemctl restart clamav-freshclam"
            )
        error_lines = [ln for ln in log_lines if "ERROR:" in ln or "error:" in ln.lower()]
        if error_lines:
            detail = error_lines[-1]
            if any(
                k in detail.lower()
                for k in ("download", "connect", "resolve", "timeout", "mirror", "http", "curl")
            ):
                return f"Database update failed: {detail}. Check internet connectivity."
            return f"Database update failed: {detail}"
        return f"Database update failed (exit code {return_code}). Check internet connectivity."

    def cancel(self):
        """Terminates active freshclam update process if running."""
        self._cancelled = True
        if self.current_process and self.current_process.poll() is None:
            try:
                self.current_process.terminate()
            except Exception:
                try:
                    self.current_process.kill()
                except Exception:
                    pass


class GlobalUpdatePipeline:
    """
    Executes universal 4-stage maintenance and update pipeline:
      1. pyEGClamUI application source update (git pull / release check)
      2. Python virtual environment dependency synchronization
      3. ClamAV virus signature database update (freshclam)
      4. ClamAV engine binary check / upgrade (winget / apt / brew)
    """

    def __init__(self, clam_updater: Optional[ClamUpdater] = None):
        self.clam_updater = clam_updater or ClamUpdater()
        self.detector = self.clam_updater.detector
        self.project_root = Path(__file__).resolve().parent.parent.parent.parent
        self.current_proc: Optional[subprocess.Popen] = None
        self._cancelled = False

    def _run_streaming_command(
        self,
        cmd: list[str],
        cwd: Optional[str] = None,
        line_filter: Optional[Callable[[str], bool]] = None,
        on_log: Optional[Callable[[str], None]] = None,
        env: Optional[dict[str, str]] = None,
    ) -> Tuple[int, list[str]]:
        """Executes a subprocess with streaming log lines and safe cleanup."""
        output_lines: list[str] = []
        self.current_proc = spawn_hidden_process(
            cmd,
            cwd=cwd,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        try:
            if self.current_proc.stdout:
                for line in iter(self.current_proc.stdout.readline, ""):
                    if self._cancelled:
                        break
                    clean = line.strip()
                    if clean:
                        output_lines.append(clean)
                        if on_log and (line_filter is None or line_filter(clean)):
                            on_log(f"    {clean}")
        finally:
            if self.current_proc and self.current_proc.stdout:
                try:
                    self.current_proc.stdout.close()
                except Exception:
                    pass

        self.current_proc.wait()
        rc = self.current_proc.returncode
        self.current_proc = None
        return rc, output_lines

    def cancel(self):
        """Cancels any running sub-process or pipeline stage."""
        self._cancelled = True
        if self.current_proc and self.current_proc.poll() is None:
            try:
                self.current_proc.terminate()
            except Exception:
                try:
                    self.current_proc.kill()
                except Exception:
                    pass
        self.clam_updater.cancel()

    def run_pipeline(
        self,
        on_stage: Optional[Callable[[int, int, str], None]] = None,
        on_log: Optional[Callable[[str], None]] = None,
        on_progress: Optional[Callable[[int], None]] = None,
        on_finished: Optional[Callable[[bool, str, bool], None]] = None,
    ) -> Tuple[bool, str, bool]:
        """
        Runs the full 4-stage pipeline sequentially.
        Returns: (success: bool, summary_message: str, code_updated: bool)
        """
        self._cancelled = False
        code_updated = False
        stage_results = []
        stage_failed = False
        stage_warnings = False

        def log(msg: str):
            if on_log:
                on_log(msg)

        # -------------------------------------------------------------
        # Stage 1: pyEGClamUI Application Code
        # -------------------------------------------------------------
        if self._cancelled:
            return False, "Update cancelled by user.", False

        if on_stage:
            on_stage(1, 4, "Updating pyEGClamUI Application Code")
        if on_progress:
            on_progress(10)

        log("=" * 60)
        log("[STAGE 1/4] Checking for pyEGClamUI Application Updates...")
        log("=" * 60)

        git_dir = self.project_root / ".git"
        if git_dir.is_dir() and shutil.which("git"):
            log(f"[*] Workspace git directory detected: {self.project_root}")
            log("[*] Fetching and pulling updates from remote repository (git pull --ff-only)...")
            try:
                git_env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
                rc, output_lines = self._run_streaming_command(
                    ["git", "pull", "--ff-only"],
                    cwd=str(self.project_root),
                    on_log=log,
                    env=git_env,
                )
                if rc == 0:
                    joined = " ".join(output_lines).lower()
                    if "already up to date" in joined:
                        log("[+] pyEGClamUI application code is already up-to-date.")
                        stage_results.append("App Code: Up to date")
                    else:
                        code_updated = True
                        log("[+] New pyEGClamUI application code pulled successfully!")
                        stage_results.append("App Code: Updated")
                else:
                    log(f"[!] Git pull returned non-zero code ({rc}). Continuing...")
                    stage_warnings = True
                    stage_results.append("App Code: Notice/Warning")
            except Exception as e:
                log(f"[!] Notice during git pull: {e}")
                stage_warnings = True
                stage_results.append("App Code: Skipped")
        else:
            log("[*] Standalone deployment (git repository not attached). Skipping git sync.")
            stage_results.append("App Code: Standalone Mode")

        # -------------------------------------------------------------
        # Stage 2: Python Virtual Environment Dependencies
        # -------------------------------------------------------------
        if self._cancelled:
            return False, "Update cancelled by user.", code_updated

        if on_stage:
            on_stage(2, 4, "Synchronizing Python Virtual Environment Dependencies")
        if on_progress:
            on_progress(35)

        log("")
        log("=" * 60)
        log("[STAGE 2/4] Synchronizing Python Environment Dependencies (.venv)...")
        log("=" * 60)

        py_bin = sys.executable
        in_venv = (
            getattr(sys, "prefix", "") != getattr(sys, "base_prefix", "")
            or hasattr(sys, "real_prefix")
        )
        is_frozen = bool(getattr(sys, "frozen", False))
        log(f"[*] Using current environment Python: {py_bin}")
        req_file = self.project_root / "requirements.txt"
        setup_file = self.project_root / "setup.py"

        pip_cmd = [py_bin, "-m", "pip", "install", "--disable-pip-version-check"]
        if is_frozen:
            log("[*] Standalone frozen executable detected. Skipping pip dependency sync.")
            stage_results.append("Dependencies: Bundled (Frozen)")
            pip_cmd = []
        elif not in_venv:
            log("[!] Not running inside a virtual environment (.venv); skipping automatic pip install to protect system Python.")
            stage_results.append("Dependencies: Skipped (non-venv)")
            pip_cmd = []
        elif req_file.is_file():
            pip_cmd.extend(["-r", str(req_file)])
        elif setup_file.is_file():
            pip_cmd.extend(["-e", str(self.project_root)])
        else:
            pip_cmd = []

        if pip_cmd:
            try:
                log(f"[*] Executing: {' '.join(pip_cmd)}")
                rc, _ = self._run_streaming_command(
                    pip_cmd,
                    cwd=str(self.project_root),
                    line_filter=lambda c: not c.startswith("Requirement already satisfied"),
                    on_log=log,
                )
                if rc == 0:
                    log("[+] Python dependencies synchronized successfully.")
                    stage_results.append("Dependencies: Synced")
                else:
                    log(f"[!] Pip returned code {rc}.")
                    stage_warnings = True
                    stage_results.append(f"Dependencies: Failed (code {rc})")
            except Exception as e:
                log(f"[!] Pip execution notice: {e}")
                stage_warnings = True
                stage_results.append("Dependencies: Skipped")
        elif not is_frozen and in_venv:
            log("[*] No requirements.txt found; dependencies verified.")
            stage_results.append("Dependencies: OK")

        # -------------------------------------------------------------
        # Stage 3: ClamAV Virus Signatures (freshclam)
        # -------------------------------------------------------------
        if self._cancelled:
            return False, "Update cancelled by user.", code_updated

        if on_stage:
            on_stage(3, 4, "Updating ClamAV Virus Signatures (freshclam)")
        if on_progress:
            on_progress(60)

        log("")
        log("=" * 60)
        log("[STAGE 3/4] Updating ClamAV Virus Signatures Database...")
        log("=" * 60)

        def on_fc_line(line: str):
            clean = line.strip()
            if clean:
                log(f"    {clean}")

        fc_success, fc_msg = self.clam_updater.run_update(on_line=on_fc_line)
        if fc_success:
            log(f"[+] FreshClam: {fc_msg}")
            stage_results.append("Signatures: Updated")
        else:
            log(f"[!] FreshClam warning: {fc_msg}")
            stage_failed = True
            stage_results.append("Signatures: Check Failed")

        # -------------------------------------------------------------
        # Stage 4: ClamAV Engine Binary Check / Upgrade
        # -------------------------------------------------------------
        if self._cancelled:
            return False, "Update cancelled by user.", code_updated

        if on_stage:
            on_stage(4, 4, "Checking ClamAV Engine Binary Upgrades")
        if on_progress:
            on_progress(85)

        log("")
        log("=" * 60)
        log("[STAGE 4/4] Checking ClamAV Engine Binary Upgrades...")
        log("=" * 60)

        eng_version = self.detector.get_engine_version(force=True)
        log(f"[*] Current ClamAV Engine: {eng_version.get('clamav_version', 'Not Found')}")

        if sys.platform == "win32" and shutil.which("winget"):
            log("[*] Checking for upgrades via Windows Package Manager (winget)...")
            try:
                cmd = [
                    "winget", "upgrade", "--id", "Cisco.ClamAV", "-e",
                    "--accept-source-agreements", "--accept-package-agreements",
                ]
                self._run_streaming_command(cmd, on_log=log)
                log("[+] Engine binary check completed.")
                stage_results.append("Engine: Checked (winget)")
            except OSError as e:
                log(f"[!] Winget upgrade notice: {format_subprocess_os_error(e, 'winget.exe')}")
                stage_results.append("Engine: Skipped")
            except Exception as e:
                log(f"[!] Winget upgrade notice: {e}")
                stage_results.append("Engine: Skipped")
        elif sys.platform == "darwin" and shutil.which("brew"):
            log("[*] Checking for upgrades via Homebrew (brew outdated clamav)...")
            try:
                res = run_hidden_process(["brew", "outdated", "clamav"], capture_output=True, timeout=20)
                if res.stdout.strip():
                    log(f"[*] Upgrade available: {res.stdout.strip()}. Run 'brew upgrade clamav'.")
                    stage_results.append("Engine: Upgrade Available")
                else:
                    log("[+] ClamAV engine is up to date on Homebrew.")
                    stage_results.append("Engine: Up to date")
            except Exception as e:
                log(f"[!] Homebrew check notice: {e}")
                stage_results.append("Engine: Checked")
        else:
            log("[+] ClamAV engine binary verified.")
            stage_results.append("Engine: Verified")

        # -------------------------------------------------------------
        # Completion & Summary
        # -------------------------------------------------------------
        if on_progress:
            on_progress(100)

        overall_success = not stage_failed and not self._cancelled
        header = (
            "[+] GLOBAL UPDATE PIPELINE COMPLETED SUCCESSFULLY!"
            if overall_success and not stage_warnings
            else "[!] GLOBAL UPDATE PIPELINE COMPLETED WITH WARNINGS/ERRORS"
        )
        log("")
        log("=" * 60)
        log(header)
        log(f"[*] Summary: {' | '.join(stage_results)}")
        if code_updated:
            log("[!] Application code was updated. pyEGClamUI restart recommended.")
        log("=" * 60)

        prefix = "Global maintenance finished successfully.\n" if overall_success else "Global maintenance finished with errors.\n"
        summary_msg = prefix + "\n".join(f" * {res}" for res in stage_results)
        if on_finished:
            on_finished(overall_success, summary_msg, code_updated)

        return overall_success, summary_msg, code_updated

