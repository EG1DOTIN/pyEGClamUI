"""
pyEGClamUI - Deterministic System Capability Inspector.

Evaluates hardware and OS capabilities (CPU architecture, pointer bit-width,
OS/libc version, physical RAM) against deterministic thresholds to route to
the appropriate GUI tier:
  - Tier 1: Modern Qt6 / PySide6 Suite (64-bit, modern OS, RAM >= 4.0 GB)
  - Tier 2: pyEGClamUI Lite Tkinter Dashboard (32-bit, legacy/EOL OS, OR RAM < 4.0 GB)
"""

import os
import platform
import subprocess
import sys
from typing import Any, Literal

GuiTier = Literal["pyside6", "tkinter"]

# Deterministic Threshold Limits:
# Physical RAM >= 4.0 GB qualifies for Tier 1. We calibrate the byte threshold to 3.75 GB
# to account for BIOS and hardware integrated GPU (VRAM) reservations common on 4.0 GB machines.
MIN_RAM_BYTES_TIER1: int = int(3.75 * 1024 * 1024 * 1024)
MIN_GLIBC_VERSION_TIER1: tuple[int, int] = (2, 28)
MIN_MACOS_MAJOR_TIER1: int = 12
MIN_WINDOWS_MAJOR_TIER1: int = 10
LEGACY_ARCHS: set[str] = {
    "i386", "i486", "i586", "i686", "x86", "armv6", "armv6l", "armv7", "armv7l", "armv7a", "armv7b", "armhf"
}


def _parse_version_tuple(raw: str) -> tuple[int, ...]:
    """Extracts leading numeric version components (e.g., '2.27' -> (2, 27))."""
    parts: list[int] = []
    for token in raw.strip().split("."):
        digits = ""
        for ch in token:
            if ch.isdigit():
                digits += ch
            else:
                break
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts)


def _get_linux_glibc_version() -> tuple[int, ...] | None:
    """Returns running system glibc version on Linux, or None if unavailable."""
    try:
        import ctypes

        libc = ctypes.CDLL("libc.so.6")
        gnu_get_libc_version = libc.gnu_get_libc_version
        gnu_get_libc_version.restype = ctypes.c_char_p
        raw_ver = gnu_get_libc_version().decode("ascii", errors="ignore")
        parsed = _parse_version_tuple(raw_ver)
        if len(parsed) >= 2:
            return parsed
    except Exception:
        pass

    try:
        libc_name, libc_ver = platform.libc_ver()
        if libc_name.lower() == "glibc" and libc_ver:
            parsed = _parse_version_tuple(libc_ver)
            if len(parsed) >= 2:
                return parsed
    except Exception:
        pass
    return None


def is_legacy_or_eol_os() -> tuple[bool, str]:
    """
    Returns (is_legacy, reason) when running on an older/EOL OS where modern
    Qt6 / PySide6 wheels are unsupported or prone to native crashes.
    """
    if sys.platform.startswith("linux"):
        glibc_ver = _get_linux_glibc_version()
        if glibc_ver and glibc_ver[:2] < MIN_GLIBC_VERSION_TIER1:
            return True, f"glibc {'.'.join(map(str, glibc_ver[:2]))} < 2.28"

        os_release = "/etc/os-release"
        if os.path.isfile(os_release):
            try:
                info: dict[str, str] = {}
                with open(os_release, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if "=" in line and not line.startswith("#"):
                            k, v = line.split("=", 1)
                            info[k.strip()] = v.strip().strip('"').strip("'").lower()
                distro = info.get("ID", "")
                ver_tuple = _parse_version_tuple(info.get("VERSION_ID", ""))
                if distro == "ubuntu" and ver_tuple and ver_tuple[:2] < (20, 4):
                    return True, f"Ubuntu {info.get('VERSION_ID', '')} (EOL)"
                if distro == "debian" and ver_tuple and ver_tuple[0] < 11:
                    return True, f"Debian {info.get('VERSION_ID', '')} (EOL)"
            except Exception:
                pass

    elif sys.platform == "darwin":
        try:
            mac_ver = _parse_version_tuple(platform.mac_ver()[0])
            if mac_ver and mac_ver[0] < MIN_MACOS_MAJOR_TIER1:
                return True, f"macOS {platform.mac_ver()[0]} < {MIN_MACOS_MAJOR_TIER1}"
        except Exception:
            pass

    elif sys.platform == "win32":
        try:
            win_ver = sys.getwindowsversion()
            if win_ver.major < MIN_WINDOWS_MAJOR_TIER1:
                return True, f"Windows {win_ver.major}.{win_ver.minor} < 10"
        except Exception:
            pass

    return False, ""


def is_64bit_architecture() -> bool:
    """
    Returns True if the runtime environment and CPU architecture are strictly 64-bit.
    Evaluates both pointer address space (sys.maxsize) and CPU machine string.
    """
    arch = platform.machine().lower().strip()
    is_pointer_64 = sys.maxsize > (2**32)
    is_legacy = (
        arch in LEGACY_ARCHS
        or any(legacy in arch for legacy in ("i386", "i486", "i586", "i686", "armv7", "armv6"))
    )
    return is_pointer_64 and not is_legacy


def get_total_ram_bytes() -> int:
    """
    Determines total physical system RAM in bytes using standard library,
    psutil, or OS-native kernel counters.
    """
    # 1. psutil (standard cross-platform dependency if installed)
    try:
        import psutil

        return int(psutil.virtual_memory().total)
    except Exception:
        pass

    # 2. Linux /proc/meminfo
    if sys.platform.startswith("linux") and os.path.isfile("/proc/meminfo"):
        try:
            with open("/proc/meminfo", "r", encoding="utf-8") as f:
                for line in f:
                    if line.startswith("MemTotal:"):
                        kb = int(line.split()[1])
                        return kb * 1024
        except Exception:
            pass

    # 3. macOS sysctl hw.memsize
    if sys.platform == "darwin":
        try:
            res = subprocess.run(
                ["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, check=True
            )
            return int(res.stdout.strip())
        except Exception:
            pass

    # 4. Windows ctypes GlobalMemoryStatusEx
    if sys.platform == "win32":
        try:
            import ctypes

            class MemoryStatusEx(ctypes.Structure):
                _fields_ = [
                    ("dwLength", ctypes.c_ulong),
                    ("dwMemoryLoad", ctypes.c_ulong),
                    ("ullTotalPhys", ctypes.c_ulonglong),
                    ("ullAvailPhys", ctypes.c_ulonglong),
                    ("ullTotalPageFile", ctypes.c_ulonglong),
                    ("ullAvailPageFile", ctypes.c_ulonglong),
                    ("ullTotalVirtual", ctypes.c_ulonglong),
                    ("ullAvailVirtual", ctypes.c_ulonglong),
                    ("sullAvailExtendedVirtual", ctypes.c_ulonglong),
                ]

            stat = MemoryStatusEx()
            stat.dwLength = ctypes.sizeof(MemoryStatusEx)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                return int(stat.ullTotalPhys)
        except Exception:
            pass

    # Safe default: on 64-bit assume 8 GB, on 32-bit assume 2 GB
    return (8 if is_64bit_architecture() else 2) * 1024 * 1024 * 1024


def determine_gui_tier(user_override: str | None = None) -> GuiTier:
    """
    Deterministically evaluates system capabilities to pick the appropriate GUI tier.
    Does NOT rely on trial-and-error PySide6 imports.

    Returns:
      - 'pyside6': Modern Qt6 GUI (64-bit, modern OS, RAM >= 4.0 GB)
      - 'tkinter': pyEGClamUI Lite Dashboard (32-bit, legacy/EOL OS, OR RAM < 4.0 GB)
    """
    # Explicit user CLI / config override
    if user_override:
        norm = user_override.strip().lower()
        if norm in ("pyside6", "qt6", "qt", "tier1"):
            return "pyside6"
        if norm in ("tkinter", "tk", "lite", "tier2"):
            return "tkinter"

    # Deterministic limit checks: architecture, legacy/EOL OS, then RAM
    if not is_64bit_architecture():
        return "tkinter"

    is_legacy, _ = is_legacy_or_eol_os()
    if is_legacy:
        return "tkinter"

    total_ram = get_total_ram_bytes()
    if total_ram < MIN_RAM_BYTES_TIER1:
        return "tkinter"

    return "pyside6"


def get_system_specs() -> dict[str, Any]:
    """Returns a dictionary summarizing detected system specifications and assigned GUI tier."""
    arch = platform.machine()
    is_64 = is_64bit_architecture()
    is_legacy, legacy_reason = is_legacy_or_eol_os()
    ram_bytes = get_total_ram_bytes()
    ram_gb = round(ram_bytes / (1024**3), 2)
    tier = determine_gui_tier()

    return {
        "platform": sys.platform,
        "os_release": f"{platform.system()} {platform.release()}",
        "machine": arch,
        "is_64bit": is_64,
        "is_legacy_os": is_legacy,
        "legacy_os_reason": legacy_reason,
        "ram_bytes": ram_bytes,
        "ram_gb": ram_gb,
        "gui_tier": tier,
        "gui_name": "Modern Qt6 Suite" if tier == "pyside6" else "pyEGClamUI Lite (Tkinter)",
    }
