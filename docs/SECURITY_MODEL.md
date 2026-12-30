# Security, Privacy & Safety Architecture

**pyEGClamUI** is engineered with an uncompromising focus on user privacy, subprocess execution safety, permission lockdown, and open-source integrity.

---

## 1. Zero Silent Telemetry Policy

* **Source Implementation**: [`../src/pyegclamui/gui/main_window.py`](../src/pyegclamui/gui/main_window.py) (`copy_diagnostics_to_clipboard`)

```mermaid
graph LR
    App["pyEGClamUI Desktop App"] -- "NO Network Beacons" --> RemoteServer["Remote or Cloud Servers"]
    App -- "NO Machine Identifiers" --> TelemetryDB[("Analytics Databases")]
    App -- "User-Initiated Export Only" --> Clipboard["Local System Clipboard or File"]
```

### Explicit Privacy Guarantees

1. **No Background Telemetry**: pyEGClamUI never collects, aggregates, or transmits user identifiers, MAC addresses, public IP addresses, hostnames, usernames, or hardware profiles.
2. **Transparent Diagnostics**: Diagnostic information is exclusively generated when explicitly triggered by the user via the "Copy Diagnostics" button and remains strictly on the user's local machine.
3. **Offline Operation**: pyEGClamUI operates completely offline without internet access, with the sole exception of the user-initiated `freshclam` signature database update connecting directly to official Cisco ClamAV mirrors (`database.clamav.net`).

---

## 2. Secure Subprocess Execution Protocols

* **Source Implementation**: [`../src/pyegclamui/core/scanner.py`](../src/pyegclamui/core/scanner.py) (`ClamScanner`), [`../src/pyegclamui/core/updater.py`](../src/pyegclamui/core/updater.py) (`ClamUpdater`)

External process execution is a frequent vector for command injection vulnerabilities in desktop antivirus frontends. pyEGClamUI enforces strict security controls:

### Execution Security Principles

| Risk Vector | Vulnerable Approach | pyEGClamUI Hardened Approach |
| :--- | :--- | :--- |
| **Shell Injection** | `shell=True` with formatted string | `shell=False` strictly enforced; arguments passed as discrete lists |
| **Path Traversal** | Raw string concatenation (`path + "/file"`) | Modern `pathlib.Path` resolution and validation |
| **Whitespace in Paths** | Unquoted string execution (`C:\Program Files\...`) | Discrete argument array items; OS handles argument spacing natively |
| **Process Hangs** | Unbounded blocking calls (`proc.wait()`) | Managed worker threads with timeouts, cooperative cancellation, and exit-code checks |
| **Daemon Protocol Injection** | Newline-terminated `CONTSCAN path\n` | Rejects `\r`, `\n`, `\0` control chars; uses null-terminated `zCONTSCAN path\0` framing |
| **Tampered Installer Binary** | Unverified download or magic-bytes only | Pinned ClamAV Windows `1.5.5` with isolated temp dir, GitHub Release SHA-256 check, and Authenticode verification |

---

## 3. Filesystem Isolation & Quarantine Vault Safety

* **Source Implementation**: [`../src/pyegclamui/core/quarantine.py`](../src/pyegclamui/core/quarantine.py) (`QuarantineManager`)

```mermaid
graph TD
    Threat["Detected Malicious File: malware.exe"] --> CalcHash["1. Compute SHA-256 Checksum"]
    CalcHash --> GenUUID["2. Generate Unique UUID v4"]
    GenUUID --> MoveVault["3. Atomic Move to User Vault"]
    MoveVault --> Rename["4. Rename: UUID.quarantine"]
    Rename --> Record["5. Write metadata.json Manifest"]
    Record --> Permission["6. Restrict Vault Permissions to 0o700"]
```

### Safety Controls Implemented

1. **Non-Executable Extension Renaming**: Malicious files are stripped of their executable extensions (`.exe`, `.dll`, `.sh`, `.elf`, `.bat`, `.cmd`) and renamed to `{id}_{sanitized_name}.quarantine`, completely preventing accidental double-click execution by the user or OS.
2. **Symlink & Vault Containment Guards**: Symlinks are refused during quarantine so link targets are never moved unintentionally. Restore and delete verify that vault filenames resolve strictly inside `quarantine_dir`, blocking tampered-metadata path traversal.
3. **Owner-Only File & Directory Permissions**: On POSIX systems, config, data, logs, and quarantine directories use `0o700`, and individual `.quarantine` files and `.json` manifests use `0o600` written atomically.
4. **Cryptographic Fingerprinting**: Files are hashed with SHA-256 prior to isolation and tracked inside the companion JSON manifest.
5. **Safe Deletion Priority**: When configured to delete threats, pyEGClamUI uses the native OS Trash / Recycle Bin (`send2trash`). If Trash fails, it reports `Trash Failed` and leaves the file untouched rather than silently permanently deleting it.

---

## 4. 100% Free & Open-Source (FOSS) Compliance

pyEGClamUI adheres to an absolute **100% FOSS policy**. No commercial, proprietary, closed-source, or telemetry-bundled libraries are permitted.

### Dependency License Audit Matrix

| Dependency | Version Scope | License | Type | Verified Purpose |
| :--- | :--- | :--- | :--- | :--- |
| **Python** | `>= 3.9` | PSF License | FOSS Core | Python Runtime |
| **PySide6** | `>= 6.2.0` | LGPL-3.0 | FOSS GUI | Official Qt for Python UI framework (64-bit platforms) |
| **psutil** | `>= 5.9.0` | BSD-3-Clause | FOSS System | Cross-platform drive & active process enumeration |
| **watchdog** | `>= 3.0.0` | Apache-2.0 | FOSS Monitor | Native OS filesystem event observation |
| **send2trash** | `>= 1.8.0` | BSD-3-Clause | FOSS Utility | Native OS Recycle Bin / Trash integration |
| **pytest** | `>= 7.0.0` | MIT | FOSS Test | Automated unit and regression testing |

> [!NOTE]
> The third-party `clamd` PyPI package was removed in `v3.3.0` because pyEGClamUI uses its own pure-stdlib socket client ([`daemon.py`](../src/pyegclamui/core/daemon.py)).
