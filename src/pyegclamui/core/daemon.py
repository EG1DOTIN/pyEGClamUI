"""
ClamAV Daemon (clamd) socket client and communication manager for pyEGClamUI.
Provides Unix domain socket and TCP socket communication with clamd across Linux, macOS, and Windows.
"""

import io
import re
import socket
import struct
import sys
import time
from pathlib import Path
from typing import Any, BinaryIO, Dict, List, Optional, Tuple, Union

from pyegclamui.core.config import Config

_RE_CLAMD_ERROR = re.compile(r"^(.*?):\s+(.+?)\s+ERROR$")
_RE_CLAMD_OK = re.compile(r"^(.*):\s+OK$")


class ClamDaemonClient:
    """
    Client for interacting with the ClamAV daemon (clamd) via Unix or TCP sockets.
    Implements standard ClamAV protocol commands: PING, VERSION, STATS, RELOAD,
    SCAN, CONTSCAN, MULTISCAN, and INSTREAM.
    """

    STANDARD_UNIX_SOCKETS: List[Path] = [
        Path("/var/run/clamav/clamd.ctl"),
        Path("/run/clamav/clamd.ctl"),
        Path("/var/run/clamd.scan/clamd.sock"),
        Path("/run/clamd.scan/clamd.sock"),
        Path("/tmp/clamd.socket"),
        Path("/opt/homebrew/var/run/clamav/clamd.sock"),
        Path("/opt/homebrew/var/run/clamav/clamd.ctl"),
        Path("/usr/local/var/run/clamav/clamd.sock"),
    ]

    def __init__(
        self,
        unix_socket: Optional[Union[str, Path]] = None,
        tcp_host: Optional[str] = None,
        tcp_port: Optional[int] = None,
        timeout: float = 2.0,
    ):
        self.config = Config.get_instance()
        self.unix_socket = Path(unix_socket) if unix_socket else None
        self.tcp_host = tcp_host
        self.tcp_port = tcp_port
        self.timeout = timeout

    def _resolve_socket_target(self) -> Tuple[Optional[str], Optional[Tuple[str, int]]]:
        """
        Determines the socket target to connect to.
        Returns (unix_socket_path_str, None) or (None, (tcp_host, tcp_port)).
        """
        # 1. Custom or explicit Unix socket
        if self.unix_socket and self.unix_socket.exists():
            return str(self.unix_socket), None

        configured_unix = self.config.get("scan_settings", "clamd_unix_socket", default="")
        if configured_unix and Path(configured_unix).exists():
            return configured_unix, None

        # 2. Probe standard Unix sockets if AF_UNIX is available
        if hasattr(socket, "AF_UNIX"):
            for candidate in self.STANDARD_UNIX_SOCKETS:
                if candidate.exists():
                    return str(candidate), None

        # 3. Fallback to TCP Socket
        host = self.tcp_host or self.config.get(
            "scan_settings", "clamd_tcp_host", default="127.0.0.1"
        )
        raw_port = self.tcp_port if self.tcp_port is not None else self.config.get(
            "scan_settings", "clamd_tcp_port", default=3310
        )
        try:
            port = int(raw_port)
        except (TypeError, ValueError):
            port = 3310
        return None, (host, port)

    def _create_socket(
        self,
        timeout: Optional[float] = None,
        resolved: Optional[Tuple[Optional[str], Optional[Tuple[str, int]]]] = None,
    ) -> socket.socket:
        """Establishes and returns an open socket connection to clamd."""
        eff_timeout = timeout if timeout is not None else self.timeout
        unix_path, tcp_target = resolved if resolved is not None else self._resolve_socket_target()

        if unix_path and hasattr(socket, "AF_UNIX"):
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.settimeout(eff_timeout)
            s.connect(unix_path)
            return s
        elif tcp_target:
            host, port = tcp_target
            s = socket.create_connection((host, port), timeout=eff_timeout)
            return s
        else:
            raise ConnectionRefusedError("No viable clamd Unix socket or TCP target found.")

    def check_connection_with_latency(self, timeout: float = 0.5) -> Tuple[bool, str, Optional[float]]:
        """
        Verifies whether clamd is reachable via a single PING and measures latency (ms).
        Returns: (is_online, connection_description, latency_ms)
        """
        resolved = self._resolve_socket_target()
        unix_path, tcp_target = resolved
        target_name = (
            f"Unix Socket ({unix_path})"
            if unix_path
            else f"TCP ({tcp_target[0]}:{tcp_target[1]})"
            if tcp_target
            else "Unknown"
        )

        try:
            start = time.perf_counter()
            with self._create_socket(timeout=timeout, resolved=resolved) as s:
                s.sendall(b"PING\n")
                resp = s.recv(32).strip()
                if b"PONG" in resp:
                    elapsed_ms = max(0.1, round((time.perf_counter() - start) * 1000.0, 2))
                    return True, target_name, elapsed_ms
        except (OSError, ConnectionError, socket.timeout):
            pass

        return False, "Offline", None

    def check_connection(self, timeout: float = 0.5) -> Tuple[bool, str]:
        """
        Verifies whether clamd is reachable and responding to PING.
        Returns: (is_online, connection_description)
        """
        is_online, target_name, _ = self.check_connection_with_latency(timeout=timeout)
        return is_online, target_name

    def ping(self) -> bool:
        """Sends PING to clamd; returns True if PONG is received."""
        try:
            with self._create_socket() as s:
                s.sendall(b"PING\n")
                resp = s.recv(32).strip()
                return b"PONG" in resp
        except (OSError, ConnectionError, socket.timeout):
            return False

    def version(self) -> str:
        """Queries clamd for the engine version and signature date."""
        try:
            with self._create_socket() as s:
                s.sendall(b"VERSION\n")
                resp = s.recv(256).decode("utf-8", errors="replace").strip()
                return resp
        except (OSError, ConnectionError, socket.timeout) as e:
            return f"Error querying clamd version: {e}"

    def stats(self) -> str:
        """Queries clamd for daemon statistics (queue, threads, memory)."""
        try:
            with self._create_socket() as s:
                s.sendall(b"STATS\n")
                chunks = []
                while True:
                    data = s.recv(1024)
                    if not data:
                        break
                    chunks.append(data.decode("utf-8", errors="replace"))
                return "".join(chunks).strip()
        except (OSError, ConnectionError, socket.timeout) as e:
            return f"Error querying clamd stats: {e}"

    def reload(self) -> bool:
        """Commands clamd to reload its signature database into memory."""
        try:
            with self._create_socket() as s:
                s.sendall(b"RELOAD\n")
                resp = s.recv(64).strip()
                return b"RELOADING" in resp
        except (OSError, ConnectionError, socket.timeout):
            return False

    def shutdown(self) -> bool:
        """Requests graceful shutdown of clamd daemon (if permitted)."""
        try:
            with self._create_socket() as s:
                s.sendall(b"SHUTDOWN\n")
                return True
        except (OSError, ConnectionError, socket.timeout):
            return False

    @staticmethod
    def parse_response_line(line: str) -> Dict[str, Any]:
        """
        Parses a single clamd response line.
        Formats:
          '/path/to/file: OK'
          '/path/to/file: Eicar-Test-Signature FOUND'
          '/path/to/file: Can't open file: Permission denied ERROR'
        """
        line = line.strip(" \t\r\n\x00")
        if not line:
            return {"status": "EMPTY", "path": "", "threat": "", "error": ""}

        m_ok = _RE_CLAMD_OK.match(line)
        if m_ok:
            return {"status": "OK", "path": m_ok.group(1).strip(), "threat": "", "error": ""}

        if line.endswith("FOUND"):
            parts = line.rsplit(":", 1)
            if len(parts) == 2:
                threat = parts[1].strip()[:-5].strip()
                return {"status": "FOUND", "path": parts[0].strip(), "threat": threat, "error": ""}

        m_err = _RE_CLAMD_ERROR.match(line)
        if m_err:
            return {
                "status": "ERROR",
                "path": m_err.group(1).strip(),
                "threat": "",
                "error": m_err.group(2).strip(),
            }

        parts = line.rsplit(":", 1)
        if len(parts) < 2:
            return {"status": "RAW", "path": "", "raw": line}

        return {"status": "UNKNOWN", "path": parts[0].strip(), "raw": parts[1].strip(" \t\r\n\x00")}

    def _run_scan_command(
        self,
        cmd_verb: str,
        target_path: Union[str, Path],
        cancel_event: Optional[Any] = None,
    ) -> List[Dict[str, Any]]:
        """Executes a path-based clamd scan command with control-char injection protection."""
        raw_str = str(target_path)
        if any(ch in raw_str for ch in ("\r", "\n", "\x00")):
            return [{
                "status": "ERROR",
                "path": raw_str.replace("\r", "").replace("\n", "").replace("\x00", ""),
                "error": "Rejected path containing control characters.",
            }]
        path_str = str(Path(raw_str).resolve())
        if any(ch in path_str for ch in ("\r", "\n", "\x00")):
            return [{
                "status": "ERROR",
                "path": path_str.replace("\r", "").replace("\n", "").replace("\x00", ""),
                "error": "Rejected path containing control characters.",
            }]
        # Use null-terminated framing ('z<VERB> <path>\0') to prevent protocol injection
        cmd = f"z{cmd_verb} {path_str}\0"

        results: List[Dict[str, Any]] = []
        try:
            with self._create_socket() as s:
                s.settimeout(max(self.timeout, 60.0))
                s.sendall(cmd.encode("utf-8"))
                buffer = ""
                while True:
                    if cancel_event is not None and cancel_event.is_set():
                        break
                    data = s.recv(16384)
                    if not data:
                        break
                    buffer += data.decode("utf-8", errors="replace")
                    parts = re.split(r"[\r\n\x00]+", buffer)
                    buffer = parts[-1]
                    for line in parts[:-1]:
                        if line.strip(" \t\r\n\x00"):
                            results.append(self.parse_response_line(line))
                if buffer.strip(" \t\r\n\x00"):
                    results.append(self.parse_response_line(buffer))
        except (OSError, ConnectionError, socket.timeout) as e:
            results.append({"status": "ERROR", "path": path_str, "error": str(e)})

        return results

    def scan_path(
        self,
        target_path: Union[str, Path],
        contscan: bool = True,
        cancel_event: Optional[Any] = None,
    ) -> List[Dict[str, Any]]:
        """
        Instructs clamd to scan a file or directory path on the local filesystem.
        Uses CONTSCAN (scans whole directory without stopping on first infected file)
        or SCAN (stops on first infected file).
        """
        cmd_verb = "CONTSCAN" if contscan else "SCAN"
        return self._run_scan_command(cmd_verb, target_path, cancel_event=cancel_event)

    def multiscan(
        self,
        target_path: Union[str, Path],
        cancel_event: Optional[Any] = None,
    ) -> List[Dict[str, Any]]:
        """
        Uses MULTISCAN to scan directory trees concurrently with all available clamd threads.
        """
        return self._run_scan_command("MULTISCAN", target_path, cancel_event=cancel_event)

    def scan_stream(
        self, data_source: Union[bytes, BinaryIO], chunk_size: int = 4096
    ) -> Dict[str, Any]:
        """
        Scans an in-memory byte buffer or open binary stream via ClamAV's INSTREAM protocol.
        Format: [4-byte big-endian chunk length][chunk bytes] ... [4-byte 0x00000000].
        This completely bypasses filesystem permissions, allowing user-level applications
        to scan restricted user files with a system clamd service!
        """
        if isinstance(data_source, bytes):
            stream = io.BytesIO(data_source)
        else:
            stream = data_source

        try:
            with self._create_socket() as s:
                s.settimeout(max(self.timeout, 30.0))
                s.sendall(b"zINSTREAM\0")

                while True:
                    chunk = stream.read(chunk_size)
                    if not chunk:
                        break
                    chunk_len = len(chunk)
                    # 4 bytes unsigned int, big-endian network order
                    header = struct.pack(">I", chunk_len)
                    s.sendall(header + chunk)

                # Send 4 zero bytes to indicate end of stream
                s.sendall(struct.pack(">I", 0))

                # Read full response up to terminator or EOF
                chunks: List[str] = []
                while True:
                    data = s.recv(512)
                    if not data:
                        break
                    decoded = data.decode("utf-8", errors="replace")
                    chunks.append(decoded)
                    if "\x00" in decoded or "\n" in decoded:
                        break
                resp = "".join(chunks).strip(" \t\r\n\x00")
                return self.parse_response_line(resp)
        except (OSError, ConnectionError, socket.timeout) as e:
            return {"status": "ERROR", "path": "stream", "error": str(e)}
