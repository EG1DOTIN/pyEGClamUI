"""
Integration tests against a real local loopback TCP mock clamd server.
Exercises PING, VERSION, RELOAD, zCONTSCAN\\0, and zINSTREAM\\0 wire framing end-to-end.
"""

import socket
import struct
import threading

import pytest

from pyegclamui.core.daemon import ClamDaemonClient

pytestmark = pytest.mark.integration


def _recv_until_delim(conn: socket.socket, delims=(b"\0", b"\n")) -> bytes:
    buf = bytearray()
    while True:
        chunk = conn.recv(1)
        if not chunk or chunk in delims:
            break
        buf.extend(chunk)
    return bytes(buf)


def _handle_client(conn: socket.socket) -> None:
    try:
        cmd = _recv_until_delim(conn)
        if cmd == b"PING":
            conn.sendall(b"PONG\n")
        elif cmd == b"VERSION":
            conn.sendall(b"ClamAV 1.5.5/28000/Wed Dec 30 00:00:00 2026\n")
        elif cmd == b"RELOAD":
            conn.sendall(b"RELOADING\n")
        elif cmd.startswith(b"zCONTSCAN "):
            target = cmd[len(b"zCONTSCAN "):].decode("utf-8", errors="replace")
            conn.sendall(
                f"{target}/clean.txt: OK\x00"
                f"{target}/bad.bin: Eicar-Test-Signature FOUND\x00"
                f"{target}/locked.sys: Can't open file: Permission denied ERROR\x00".encode("utf-8")
            )
        elif cmd == b"zINSTREAM":
            payload = bytearray()
            while True:
                hdr = conn.recv(4)
                if len(hdr) < 4:
                    break
                length = struct.unpack(">I", hdr)[0]
                if length == 0:
                    break
                received = bytearray()
                while len(received) < length:
                    part = conn.recv(length - len(received))
                    if not part:
                        break
                    received.extend(part)
                payload.extend(received)
            if b"EICAR" in payload:
                conn.sendall(b"stream: Eicar-Test-Signature FOUND\x00")
            else:
                conn.sendall(b"stream: OK\x00")
    finally:
        conn.close()


@pytest.fixture
def mock_clamd_server():
    """Starts an ephemeral loopback TCP server mimicking clamd protocol responses."""
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    srv.listen(8)
    port = srv.getsockname()[1]
    stop_event = threading.Event()

    def _serve():
        srv.settimeout(0.2)
        while not stop_event.is_set():
            try:
                conn, _ = srv.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            threading.Thread(target=_handle_client, args=(conn,), daemon=True).start()

    thread = threading.Thread(target=_serve, daemon=True)
    thread.start()
    try:
        yield "127.0.0.1", port
    finally:
        stop_event.set()
        srv.close()
        thread.join(timeout=1.5)


def test_loopback_clamd_full_protocol(mock_clamd_server, tmp_path):
    """Exercises PING, VERSION, RELOAD, zCONTSCAN\\0, and zINSTREAM\\0 over real TCP loopback."""
    host, port = mock_clamd_server
    client = ClamDaemonClient(tcp_host=host, tcp_port=port, timeout=2.0)

    # Bypass any system Unix socket that happens to exist on host
    client._resolve_socket_target = lambda: (None, (host, port))

    online, desc, latency = client.check_connection_with_latency(timeout=2.0)
    assert online is True
    assert f"{host}:{port}" in desc
    assert latency is not None and latency >= 0.1

    assert "1.5.5" in client.version()
    assert client.reload() is True

    results = client.scan_path(tmp_path)
    statuses = [r["status"] for r in results]
    assert statuses == ["OK", "FOUND", "ERROR"]
    assert results[1]["threat"] == "Eicar-Test-Signature"
    assert "Permission denied" in results[2]["error"]

    clean_stream = client.scan_stream(b"safe bytes only")
    assert clean_stream["status"] == "OK"

    bad_stream = client.scan_stream(b"prefix EICAR suffix")
    assert bad_stream["status"] == "FOUND"
    assert bad_stream["threat"] == "Eicar-Test-Signature"
