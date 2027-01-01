"""
Core scanner engine for pyEGClamUI.
Handles process execution, real-time output parsing, threat remediation, and progress callbacks.
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

import psutil
from pyegclamui.core.config import AppPaths, Config
from pyegclamui.core.daemon import ClamDaemonClient
from pyegclamui.core.detector import ClamEngineDetector
from pyegclamui.core.logger import get_logger, log_scan_report
from pyegclamui.core.process import format_subprocess_os_error, spawn_hidden_process
from pyegclamui.core.quarantine import QuarantineManager

logger = get_logger("scanner")

# Pre-compiled patterns for high-throughput line parsing during large scans
_RE_THREAT = re.compile(r"^(.*):\s+(.+?)\s+FOUND$")
_RE_OK = re.compile(r"^(.*):\s+OK$")
_RE_ERROR = re.compile(r"^(.*):\s+(.+?)\s+ERROR$")
_RE_WARNING = re.compile(r"^(.*):\s+(.+?)\s+WARNING$")


class ScanType:
    QUICK_SCAN = "Quick Scan"
    FULL_SCAN = "Full Scan"
    CUSTOM_SCAN = "Custom Scan"
    MEMORY_SCAN = "Memory Scan"


class ScanReport:
    """Encapsulates scan metrics and threat detections."""

    def __init__(self, scan_type: str):
        self.scan_type = scan_type
        self.start_time = datetime.now()
        self.end_time: Optional[datetime] = None
        self.scanned_files: int = 0
        self.scanned_dirs: int = 0
        self.threats_found: int = 0
        self.threats_list: List[Dict[str, str]] = []
        self.errors_count: int = 0
        self.errors_list: List[Dict[str, str]] = []
        self.cancelled: bool = False
        self.summary_text: str = ""

    def duration_seconds(self) -> float:
        end = self.end_time or datetime.now()
        return round((end - self.start_time).total_seconds(), 1)


class ClamScanner:
    """Executes clamscan with safe arguments and parses live progress."""

    def __init__(self):
        self.config = Config.get_instance()
        self.detector = ClamEngineDetector()
        self.daemon_client = ClamDaemonClient()
        self.quarantine_mgr = QuarantineManager()
        self.current_process: Optional[subprocess.Popen] = None
        self.is_running = False
        self._cancelled = False
        self._cancel_event = threading.Event()
        self._state_lock = threading.RLock()

    def get_system_drives(self) -> List[str]:
        """Cross-platform drive partition enumeration using psutil."""
        drives = []
        try:
            for part in psutil.disk_partitions(all=False):
                mount = part.mountpoint
                if sys.platform == "win32":
                    if part.fstype and not mount.startswith(("\\\\", "//")):
                        drives.append(mount)
                else:
                    if (
                        mount in ["/", "/home"]
                        or mount.startswith(("/media/", "/run/media/", "/mnt/", "/Volumes/"))
                    ):
                        if Path(mount).is_dir():
                            drives.append(mount)
        except Exception:
            pass
        return list(dict.fromkeys(drives)) or (["C:\\"] if sys.platform == "win32" else ["/"])

    def get_quick_scan_paths(self) -> List[str]:
        """Returns standard high-risk user directories for fast scanning."""
        home = Path.home()
        candidates = [
            home / "Downloads",
            home / "Desktop",
            home / "Documents",
        ]
        if sys.platform == "win32":
            temp_dir = os.getenv("TEMP", "").strip()
            if temp_dir:
                candidates.append(Path(temp_dir))
            appdata_dir = os.getenv("APPDATA", "").strip()
            if appdata_dir:
                candidates.append(
                    Path(appdata_dir)
                    / "Microsoft"
                    / "Windows"
                    / "Start Menu"
                    / "Programs"
                    / "Startup"
                )
        else:
            candidates.extend([
                Path("/tmp"),
                home / ".local" / "bin",
            ])
        return [str(p.resolve()) for p in candidates if p and p.exists() and p.is_dir()]

    def get_running_process_targets(self) -> tuple[List[str], int]:
        """
        Enumerates unique executable binaries backing active running processes
        via psutil (and readable /proc/<pid>/exe links on Linux).
        Returns: (unique_accessible_paths, skipped_unreadable_processes)
        """
        seen: set[str] = set()
        targets: List[str] = []
        skipped = 0

        try:
            for proc in psutil.process_iter(["pid", "exe"]):
                try:
                    exe_path = proc.info.get("exe")
                    if not exe_path:
                        skipped += 1
                        continue
                    p = Path(exe_path)
                    # Strip Linux "(deleted)" suffix if binary was replaced while running
                    if str(p).endswith(" (deleted)"):
                        skipped += 1
                        continue
                    resolved = str(p.resolve())
                    if resolved in seen:
                        continue
                    if p.is_file() and os.access(resolved, os.R_OK):
                        seen.add(resolved)
                        targets.append(resolved)
                    else:
                        skipped += 1
                except (psutil.AccessDenied, psutil.NoSuchProcess, psutil.ZombieProcess, OSError):
                    skipped += 1
        except Exception as e:
            logger.warning("Failed to enumerate running processes: %s", e)

        return targets, skipped

    def build_clamscan_args(self, targets: List[str]) -> List[str]:
        """Builds safe, discrete argument array for clamscan process execution."""
        clamscan_path = self.detector.get_clamscan_path()
        if not clamscan_path:
            raise FileNotFoundError("clamscan executable not found. Please verify ClamAV is installed.")

        args = [
            clamscan_path,
            "--recursive",
            "--stdout",
            "--bell",
        ]

        db_dir = self.detector.get_active_database_dir() or AppPaths.get_database_dir()
        if db_dir.is_dir() and any(db_dir.glob("*.c*d")):
            args.extend(["--database", str(db_dir.resolve())])

        # File size limits
        raw_max_size = self.config.get("scan_settings", "max_file_size_mb", default=50)
        try:
            max_size_mb = int(raw_max_size) if raw_max_size is not None else 0
        except (TypeError, ValueError):
            max_size_mb = 50
        if max_size_mb > 0:
            args.append(f"--max-filesize={max_size_mb}M")

        # Archive extraction
        extract_archives = self.config.get("scan_settings", "extract_archives", default=True)
        if not extract_archives:
            args.append("--scan-archive=no")
        else:
            max_ext_mb = self.config.get("scan_settings", "max_extract_size_mb", default=100)
            max_ext_files = self.config.get("scan_settings", "max_extract_files", default=1000)
            max_rec = self.config.get("scan_settings", "max_recursion", default=15)
            args.extend([
                f"--max-scansize={max_ext_mb}M",
                f"--max-files={max_ext_files}",
                f"--max-recursion={max_rec}",
            ])

        # Exclusions / Inclusions
        scan_only = self.config.get("scan_settings", "include_only_extensions", default=[])
        if scan_only:
            for ext in scan_only:
                clean_ext = ext.strip().lstrip(".")
                if clean_ext:
                    args.append(f"--include=.*\\.{re.escape(clean_ext)}$")
        else:
            excludes = self.config.get("scan_settings", "exclude_extensions", default=[])
            for ext in excludes:
                clean_ext = ext.strip().lstrip(".")
                if clean_ext:
                    args.append(f"--exclude=.*\\.{re.escape(clean_ext)}$")

        # Target paths
        args.extend(targets)
        return args

    def build_clamdscan_args(self, targets: List[str], conn_type: Optional[str] = None) -> List[str]:
        """
        Builds safe, discrete argument array for clamdscan daemon client execution.
        Supports Windows, Linux, and macOS platforms.
        """
        clamdscan_path = self.detector.get_clamdscan_path()
        if not clamdscan_path:
            raise FileNotFoundError("clamdscan executable not found. Please verify ClamAV is installed.")

        args = [
            clamdscan_path,
            "--stdout",
            "--multiscan",
        ]

        # On Unix/Linux/macOS: when using Unix domain socket, add --fdpass
        # so clamd can scan user-owned files without permission issues
        if sys.platform != "win32":
            if conn_type is None:
                _, conn_type = self.detector.check_daemon_socket()
            if "Unix Socket" in conn_type:
                args.append("--fdpass")

        # Check if custom clamd.conf exists
        custom_conf = self.config.get("scan_settings", "custom_clamd_conf", default="")
        if custom_conf and Path(custom_conf).is_file():
            args.extend(["--config-file", str(Path(custom_conf).resolve())])

        args.extend(targets)
        return args

    def parse_line(self, line_str: str) -> Optional[Dict[str, Any]]:
        """
        Parses a single line of output from clamscan.
        Handles threats, clean files, errors, warnings, and summary statistics.
        Robust against Windows drive letters, spaces, and colons in filenames.
        """
        line_str = line_str.strip()
        if not line_str:
            return None

        # 1. Threat detected: "<path>: <threat_name> FOUND"
        if line_str.endswith("FOUND"):
            m = _RE_THREAT.search(line_str)
            if m:
                return {
                    "type": "threat",
                    "path": m.group(1).strip(),
                    "threat": m.group(2).strip(),
                }

        # 2. Clean file: "<path>: OK"
        if line_str.endswith("OK"):
            m = _RE_OK.search(line_str)
            clean_path = m.group(1).strip() if m else line_str[:-2].strip().rstrip(":")
            return {
                "type": "ok",
                "path": clean_path,
            }

        # 3. File error: "<path>: <error_msg> ERROR"
        if line_str.endswith("ERROR"):
            m = _RE_ERROR.search(line_str)
            if m:
                return {
                    "type": "error",
                    "path": m.group(1).strip(),
                    "error": m.group(2).strip(),
                }
            return {"type": "error", "path": "", "error": line_str}

        # 4. Warning: "<path>: <warning_msg> WARNING"
        if line_str.endswith("WARNING"):
            m = _RE_WARNING.search(line_str)
            if m:
                return {
                    "type": "warning",
                    "path": m.group(1).strip(),
                    "warning": m.group(2).strip(),
                }

        # 5. Summary statistics
        if "Scanned files:" in line_str:
            try:
                count = int(line_str.split(":")[-1].strip())
                return {"type": "summary_scanned_files", "count": count}
            except ValueError:
                pass
        elif "Infected files:" in line_str:
            try:
                count = int(line_str.split(":")[-1].strip())
                return {"type": "summary_infected_files", "count": count}
            except ValueError:
                pass
        elif "Total errors:" in line_str:
            try:
                count = int(line_str.split(":")[-1].strip())
                return {"type": "summary_errors", "count": count}
            except ValueError:
                pass

        return {"type": "raw", "text": line_str}

    def _remediate_threat(self, file_path: str, threat_name: str, action_preference: int) -> str:
        """Applies configured remediation action (Report, Trash, or Quarantine)."""
        if action_preference == 2:  # Delete / Trash (never silently fall back to permanent delete)
            try:
                from send2trash import send2trash
                send2trash(file_path)
                return "Moved to Trash"
            except Exception as ex:
                logger.warning("Failed to move '%s' to Trash: %s", file_path, ex)
                return f"Trash Failed ({ex})"
        elif action_preference == 3:  # Quarantine
            q_item = self.quarantine_mgr.quarantine_file(file_path, threat_name)
            return "Quarantined" if q_item else "Quarantine Failed"
        return "Reported"

    def scan_with_daemon(
        self,
        scan_type: str,
        targets: List[str],
        on_progress: Optional[Callable[[str], None]] = None,
        on_threat: Optional[Callable[[Dict[str, str]], None]] = None,
        on_status: Optional[Callable[[str], None]] = None,
    ) -> ScanReport:
        """Executes high-performance scan using clamd Unix domain or TCP socket."""
        self.is_running = True
        self._cancelled = False
        self._cancel_event.clear()
        report = ScanReport(scan_type=scan_type)

        if not targets:
            report.summary_text = "No target paths specified for scanning."
            report.end_time = datetime.now()
            self.is_running = False
            return report

        if on_status:
            on_status(f"Starting {scan_type} via ClamAV Daemon...")

        action_preference = self.config.get("preferences", "action_on_threat", default=3)

        try:
            for target in targets:
                if self._cancelled or self._cancel_event.is_set():
                    break
                results = self.daemon_client.scan_path(
                    target, contscan=True, cancel_event=self._cancel_event
                )
                for res in results:
                    if self._cancelled or self._cancel_event.is_set():
                        break
                    status = res.get("status")
                    file_path = res.get("path", "")
                    if status == "FOUND":
                        threat_name = res.get("threat", "Threat")
                        action_taken = self._remediate_threat(file_path, threat_name, action_preference)
                        threat_info = {
                            "path": file_path,
                            "threat": threat_name,
                            "action": action_taken,
                            "time": datetime.now().strftime("%H:%M:%S"),
                        }
                        report.threats_found += 1
                        report.threats_list.append(threat_info)
                        if on_threat:
                            on_threat(threat_info)
                    elif status == "OK":
                        report.scanned_files += 1
                        if on_progress:
                            on_progress(file_path)
                    elif status == "ERROR":
                        report.errors_count += 1
                        report.errors_list.append({
                            "path": file_path,
                            "error": res.get("error", "Daemon scan error"),
                        })
        finally:
            report.end_time = datetime.now()
            report.cancelled = self._cancelled
            self.is_running = False

        log_scan_report(
            scan_type=report.scan_type,
            duration_sec=report.duration_seconds(),
            scanned_count=report.scanned_files,
            threats_count=report.threats_found,
            targets=targets,
            details="Engine: clamd daemon",
        )

        if on_status:
            status_msg = (
                "Scan cancelled."
                if report.cancelled
                else f"Scan finished. Found {report.threats_found} threat(s)."
            )
            on_status(status_msg)

        return report

    def scan(
        self,
        scan_type: str,
        targets: List[str],
        on_progress: Optional[Callable[[str], None]] = None,
        on_threat: Optional[Callable[[Dict[str, str]], None]] = None,
        on_status: Optional[Callable[[str], None]] = None,
        prefer_daemon: Optional[bool] = None,
    ) -> ScanReport:
        """
        Executes scan synchronously (intended to run inside a worker thread).
        Dynamically routes between clamdscan (daemon-accelerated) and clamscan (standalone),
        falling back gracefully based on daemon availability and binary installation.
        Works cross-platform across Windows, Linux, and macOS.
        """
        self.is_running = True
        self._cancelled = False
        report = ScanReport(scan_type=scan_type)

        if not targets:
            report.summary_text = "No target paths specified for scanning."
            report.end_time = datetime.now()
            self.is_running = False
            return report

        if prefer_daemon is None:
            prefer_daemon = self.config.get("scan_settings", "prefer_daemon", default=True)

        cmd: Optional[List[str]] = None
        engine_label = "clamscan"
        daemon_online = False
        daemon_conn = "Offline"
        using_daemon_cli = False

        # 1. Attempt daemon-accelerated clamdscan if daemon is online and preferred
        if prefer_daemon:
            daemon_online, daemon_conn = self.detector.check_daemon_socket()
            if daemon_online:
                clamdscan_path = self.detector.get_clamdscan_path()
                if clamdscan_path:
                    try:
                        cmd = self.build_clamdscan_args(targets, conn_type=daemon_conn)
                        engine_label = "clamdscan (Daemon Accelerated)"
                        using_daemon_cli = True
                        logger.info("Routing %s via %s (Daemon)", scan_type, clamdscan_path)
                    except Exception as ex:
                        logger.warning("Could not build clamdscan arguments: %s", ex)
                        cmd = None

        # 2. Fall back to standalone clamscan if clamdscan is unavailable
        if cmd is None:
            try:
                cmd = self.build_clamscan_args(targets)
                engine_label = "clamscan (Standalone)"
                logger.info("Routing %s via standalone clamscan", scan_type)
            except FileNotFoundError as fnf:
                # 3. If neither clamdscan nor clamscan is installed, try native socket streaming
                if not prefer_daemon:
                    daemon_online, _ = self.detector.check_daemon_socket()
                if daemon_online:
                    logger.info("clamscan executable not found, falling back to socket daemon scan")
                    return self.scan_with_daemon(
                        scan_type=scan_type,
                        targets=targets,
                        on_progress=on_progress,
                        on_threat=on_threat,
                        on_status=on_status,
                    )
                report.summary_text = f"Error: {fnf}"
                report.errors_count = 1
                report.errors_list.append({"error": str(fnf)})
                report.end_time = datetime.now()
                self.is_running = False
                return report
            except Exception as e:
                report.summary_text = f"Error: {e}"
                report.errors_count = 1
                report.errors_list.append({"error": str(e)})
                report.end_time = datetime.now()
                self.is_running = False
                return report

        if on_status:
            on_status(f"Starting {scan_type} via {engine_label}...")

        # Setup process using centric hidden process execution
        try:
            self.current_process = spawn_hidden_process(
                cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                bufsize=1,
            )
        except OSError as e:
            # If clamdscan failed to spawn (e.g. WinError 216), gracefully fall back to clamscan or socket scan
            if using_daemon_cli:
                logger.warning("clamdscan failed to launch (%s); falling back to standalone/socket scan", e)
                try:
                    fallback_cmd = self.build_clamscan_args(targets)
                    engine_label = "clamscan (Standalone Fallback)"
                    self.current_process = spawn_hidden_process(
                        fallback_cmd,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        bufsize=1,
                    )
                except Exception as fallback_err:
                    if daemon_online:
                        return self.scan_with_daemon(
                            scan_type=scan_type,
                            targets=targets,
                            on_progress=on_progress,
                            on_threat=on_threat,
                            on_status=on_status,
                        )
                    err_msg = format_subprocess_os_error(fallback_err, "clamscan") if isinstance(fallback_err, OSError) else str(fallback_err)
                    report.summary_text = f"Failed to start scanner process: {err_msg}"
                    report.errors_count = 1
                    report.errors_list.append({"error": report.summary_text})
                    report.end_time = datetime.now()
                    self.is_running = False
                    return report
            else:
                err_msg = format_subprocess_os_error(e, Path(cmd[0]).name)
                report.summary_text = f"Failed to start scanner process: {err_msg}"
                report.errors_count = 1
                report.errors_list.append({"error": report.summary_text})
                report.end_time = datetime.now()
                self.is_running = False
                return report
        except Exception as e:
            report.summary_text = f"Failed to start scanner process: {e}"
            report.errors_count = 1
            report.errors_list.append({"error": f"Failed to start scanner process: {e}"})
            report.end_time = datetime.now()
            self.is_running = False
            return report

        action_preference = self.config.get("preferences", "action_on_threat", default=3)

        # Output parser loop
        exit_code: Optional[int] = None
        last_error_line = ""
        fatal_error_line = ""
        has_fatal_error = False
        try:
            if self.current_process.stdout:
                for line in iter(self.current_process.stdout.readline, ""):
                    parsed = self.parse_line(line)
                    if not parsed:
                        continue

                    ptype = parsed.get("type")

                    if ptype == "threat":
                        file_path = parsed["path"]
                        threat_name = parsed["threat"]
                        action_taken = self._remediate_threat(file_path, threat_name, action_preference)

                        threat_info = {
                            "path": file_path,
                            "threat": threat_name,
                            "action": action_taken,
                            "time": datetime.now().strftime("%H:%M:%S")
                        }
                        report.threats_found += 1
                        report.threats_list.append(threat_info)

                        if on_threat:
                            on_threat(threat_info)

                    elif ptype == "ok":
                        report.scanned_files += 1
                        if on_progress:
                            on_progress(parsed["path"])

                    elif ptype == "error":
                        report.errors_count += 1
                        err_text = parsed.get("error", "")
                        if err_text:
                            last_error_line = err_text
                        report.errors_list.append({"path": parsed.get("path", ""), "error": err_text})

                    elif ptype == "warning":
                        warn_text = parsed.get("warning", "")
                        if warn_text:
                            last_error_line = warn_text
                        report.errors_list.append({"path": parsed.get("path", ""), "error": warn_text})

                    elif ptype == "raw":
                        raw_text = parsed.get("text", "")
                        raw_lower = raw_text.lower()
                        if raw_text.startswith(("LibClamAV Error:", "ERROR: Could not")):
                            last_error_line = raw_text
                            fatal_error_line = raw_text
                            has_fatal_error = True
                        elif raw_text.startswith(("ERROR:", "WARNING:", "LibClamAV Warning:")) or any(
                            phrase in raw_lower
                            for phrase in (
                                "permission denied",
                                "access denied",
                                "access is denied",
                                "operation not permitted",
                                "can't open",
                                "can't access",
                                "can't stat",
                            )
                        ):
                            last_error_line = raw_text

                    elif ptype == "summary_scanned_files":
                        report.scanned_files = parsed["count"]

                    elif ptype == "summary_infected_files":
                        if parsed["count"] > report.threats_found:
                            report.threats_found = parsed["count"]

                    elif ptype == "summary_errors":
                        report.errors_count = parsed["count"]
        finally:
            if self.current_process:
                if self.current_process.stdout:
                    try:
                        self.current_process.stdout.close()
                    except Exception:
                        pass
                try:
                    self.current_process.wait()
                    exit_code = self.current_process.returncode
                except Exception:
                    pass
            report.end_time = datetime.now()
            report.cancelled = self._cancelled
            self.is_running = False
            self.current_process = None

        # Validate scanner exit code (ClamAV: 0=clean, 1=virus found, 2=error/partial warnings)
        if not report.cancelled and exit_code is not None and exit_code not in (0, 1):
            is_fatal = has_fatal_error or (report.scanned_files == 0 and report.threats_found == 0)
            chosen_detail = fatal_error_line if (is_fatal and fatal_error_line) else last_error_line
            detail = chosen_detail or f"Scanner process exited with code {exit_code}."
            report.errors_count = max(report.errors_count, 1)
            if not any(e.get("error") == detail for e in report.errors_list):
                report.errors_list.append({"path": "", "error": detail})
            if is_fatal:
                report.summary_text = f"Error: {detail}"
                logger.error("Scanner '%s' exited with code %s: %s", engine_label, exit_code, detail)
            else:
                report.summary_text = (
                    f"Warning: Scan completed with unreadable or skipped items ({detail})"
                )
                logger.warning(
                    "Scanner '%s' completed with warnings (exit code %s): %s",
                    engine_label,
                    exit_code,
                    detail,
                )

        log_scan_report(
            scan_type=report.scan_type,
            duration_sec=report.duration_seconds(),
            scanned_count=report.scanned_files,
            threats_count=report.threats_found,
            targets=targets,
            details=f"Engine: {engine_label}",
        )

        if on_status:
            status_msg = "Scan cancelled." if report.cancelled else f"Scan finished. Found {report.threats_found} threat(s)."
            on_status(status_msg)

        return report

    def stop(self) -> None:
        """Gracefully terminates the active scan process or daemon stream."""
        with self._state_lock:
            self._cancelled = True
            self._cancel_event.set()
            proc = self.current_process
        if proc and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=2)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
        self.is_running = False


def cli_main() -> None:
    """Command-line entry point for `pyegclamui-scan`."""
    parser = argparse.ArgumentParser(description="pyEGClamUI CLI Scanner - Fast, cross-platform ClamAV interface")
    parser.add_argument("paths", nargs="*", default=["."], help="Files or directories to scan (default: current dir)")
    parser.add_argument("-q", "--quick", action="store_true", help="Perform quick scan on system risk directories")
    parser.add_argument("-f", "--full", action="store_true", help="Perform full scan on all available disk drives")
    parser.add_argument("-m", "--memory", action="store_true", help="Scan active running process binaries")
    parser.add_argument("-a", "--action", type=int, choices=[1, 2, 3], help="Action: 1=Report, 2=Trash/Delete, 3=Quarantine")
    args = parser.parse_args()

    scanner = ClamScanner()
    if args.action:
        Config.get_instance().set("preferences", "action_on_threat", args.action)

    if args.quick:
        targets = scanner.get_quick_scan_paths()
        scan_type = ScanType.QUICK_SCAN
    elif args.full:
        targets = scanner.get_system_drives()
        scan_type = ScanType.FULL_SCAN
    elif args.memory:
        targets, skipped = scanner.get_running_process_targets()
        scan_type = ScanType.MEMORY_SCAN
        if skipped:
            print(f"Note: Skipped {skipped} protected or unreadable process(es).")
    else:
        targets = [str(Path(p).resolve()) for p in args.paths]
        scan_type = ScanType.CUSTOM_SCAN

    print(f"\n--- pyEGClamUI Scanner ({scan_type}) ---")
    print(f"Target(s): {', '.join(targets)}\n")

    def on_prog(f):
        print(f" [OK] {f}")

    def on_threat(t):
        print(f" [!] THREAT: {t['threat']} in {t['path']} -> {t['action']}")

    report = scanner.scan(
        scan_type=scan_type,
        targets=targets,
        on_progress=on_prog,
        on_threat=on_threat
    )

    print("\n--- Scan Results ---")
    print(f"Duration:        {report.duration_seconds()} seconds")
    print(f"Files Scanned:   {report.scanned_files}")
    print(f"Threats Found:   {report.threats_found}")
    print(f"Errors:          {report.errors_count}")
    for t in report.threats_list:
        print(f"  * {t['threat']} ({t['path']}) -> {t['action']}")
    print("---------------------\n")


if __name__ == "__main__":
    cli_main()
