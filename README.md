# pyEGClamUI

[![Version: 3.3.0](https://img.shields.io/badge/Version-3.3.0-00C853.svg)](docs/VERSIONING.md)
[![License: GPL v3](https://img.shields.io/badge/License-GPLv3-blue.svg)](https://www.gnu.org/licenses/gpl-3.0)
[![Python: >=3.9](https://img.shields.io/badge/Python->=3.9-3776AB.svg?logo=python&logoColor=white)](https://python.org)
[![Platform: Windows | Linux | macOS](https://img.shields.io/badge/Platform-Windows%20%7C%20Linux%20%7C%20macOS-lightgrey.svg)](https://github.com/EG1DOTIN/pyEGClamUI)

**Current Stable Release**: `v3.3.0` — An open-source, cross-platform desktop GUI for ClamAV engine. Built with Python and PySide6 (Qt).

> [!TIP]
> New in **v3.3.0**: Real process **Memory Scan**, **Dark & Light theme switcher**, **single-instance window focus**, hardened `clamd`/quarantine security, and **ClamAV Windows `1.5.5`** verification. See [What Changed in v3.3.0](docs/RELEASE_NOTES_3.3.0.md) for a beginner-friendly guide.


---

![pyEGClamUI App Tour](docs/pyegclamui-app-tour.gif)

*Live walkthrough tour of pyEGClamUI desktop interface.*

---

## Features

* **Cross-Platform**: Runs natively on **Windows 10/11**, **Linux**, and **macOS**.
* **Dual-Tier Adaptive GUI Architecture**:
  * ⚡ **Tier 1 (Modern Suite)**: Powered by PySide6 / Qt6 for 64-bit machines with $\ge$ 4.0 GB physical RAM, featuring custom dark themes and rich animations.
  * 🛡️ **Tier 2 (pyEGClamUI Lite)**: Powered by Python's standard library `tkinter.ttk` for legacy 32-bit systems (`i386`/`i686`/`armhf`), lightweight distributions (**antiX**, **Puppy Linux**, **Debian 32-bit**), and resource-constrained environments ($<$ 4.0 GB RAM).
* **Engine Auto-Discovery**: Automatically discovers `clamscan`, `clamd`, and `freshclam` across system PATH, standard directories, and Homebrew paths via [`ClamEngineDetector`](src/pyegclamui/core/detector.py).
* **ClamAV Daemon Integration**: High-performance Unix domain socket (`/var/run/clamav/clamd.ctl`, `/opt/homebrew/...`) and TCP socket (`127.0.0.1:3310`) communication with `INSTREAM` chunk framing support via [`ClamDaemonClient`](src/pyegclamui/core/daemon.py).
* **Multiple Scan Modes**:
  * **Quick Scan**: Lightweight check focusing on common high-priority directories (Downloads, Desktop, Temp).
  * **Full System Scan**: Thorough scan across all accessible local storage drives and system partitions.
  * **Custom Scan**: Target specific files, folders, or external drives of your choice.
  * **Memory Scan**: Scans active processes and loaded executable modules for resident threats.
* **Live Progress Tracking**: Real-time file counters, active scanning path display, elapsed time, and threat notifications in [`ScanDialog`](src/pyegclamui/gui/scan_dialog.py) and pyEGClamUI Lite dashboard.
* **Isolated Quarantine Vault**: Quarantined threats are given unique IDs, hashed with SHA-256, isolated safely with non-executable `.quarantine` extensions, and support one-click restoration via [`QuarantineManager`](src/pyegclamui/core/quarantine.py).
* **Debounced Real-Time Guard**: Monitors Downloads and Desktop using `watchdog` with a debounce worker queue to avoid locking files being downloaded or written via [`RealTimeGuard`](src/pyegclamui/core/monitor.py).
* **Desktop & Menu Integration**: XDG desktop entry and hicolor icon integration for Linux application menus via [`LinuxDesktopManager`](src/pyegclamui/core/desktop_integration.py), macOS Menu Bar status item, and Windows System Tray daemon via [`SystemTrayManager`](src/pyegclamui/gui/tray.py).
* **FreshClam Updates**: Check and update ClamAV virus signatures with one click from the UI without requiring elevated permissions via [`ClamUpdater`](src/pyegclamui/core/updater.py).
* **Vector High-DPI UI & Native Dark Frame**: 100% procedural vector icons via [`IconFactory`](src/pyegclamui/gui/icons.py) (crisp on any scale/DPI) and native dark titlebar frame integration via [`PlatformTheme`](src/pyegclamui/gui/platform_theme.py) (Windows DWM immersive dark mode, Linux GTK dark frame, macOS).
* **Dynamic 3-Tier Protection Matrix**: Reactive visual status shield (Protected Emerald, Warning Amber, Unprotected Crimson) dynamically reflecting ClamAV binary detection, Real-Time Guard active state, and signature database freshness in [`MainWindow`](src/pyegclamui/gui/main_window.py).
* **Lightweight & Privacy-Focused**: Zero telemetry, zero tracking, no network beacons, and 100% free and open-source (GPL-3.0).

---

## Comprehensive Documentation

Detailed architectural, technical, and operational documentation is available in the [`docs/`](docs/) directory:

| Guide | Description |
| :--- | :--- |
| **[Documentation Index](docs/README.md)** | Overview map and full repository structure |
| **[Adaptive GUI Plan](docs/ADAPTIVE_GUI_DESIGN_PLAN.md)** | Dual-tier hardware routing, Tkinter Lite dashboard, and low-spec support |
| **[System Architecture](docs/ARCHITECTURE.md)** | Decoupled layers, Qt signal/slot concurrency, and threading model |
| **[Core Engines](docs/CORE_ENGINES.md)** | In-depth logic for Scanner, Detector, Daemon client, Capability Inspector, and Quarantine |
| **[Cross-Platform Matrix](docs/CROSS_PLATFORM.md)** | Directory mapping, socket discovery, 32-bit hardware support, and OS specifics |
| **[GUI Design System](docs/GUI_DESIGN_SYSTEM.md)** | PySide6 modern UI architecture, dark palette tokens, and Tkinter Lite design |
| **[Configuration & Schemas](docs/CONFIG_SCHEMA.md)** | `config.json` schema, quarantine manifests, and local diagnostic exports |
| **[CLI Reference](docs/CLI_REFERENCE.md)** | Complete CLI syntax for `pyegclamui`, `egclam`, `pyegclamui-lite`, `pyegclamui-scan`, and `pyegclamui-setup` |
| **[Security & Privacy](docs/SECURITY_MODEL.md)** | Zero-telemetry policy, subprocess argument safety, and FOSS compliance |
| **[Application Versioning](docs/VERSIONING.md)** | SemVer policy, single source of truth (SSOT), and release bumping workflow |
| **[Universal Setup Suite](setup/README.md)** | One-liner installers, global updater (`--update`), and desktop shortcut engine |


---

## System & OS Requirements

Requires **Python `3.9+`** (`setuptools >= 61.0`) and **ClamAV** (`clamscan` / `freshclam`). Full PySide6/Qt6 builds require 64-bit platforms (`PySide6 >= 6.2.0`).

| Platform | 🟢 Tier 1 (Qt6 / PySide6) | 🟡 Tier 2 (Tkinter Lite / CLI) | ❌ Not Supported |
| :--- | :--- | :--- | :--- |
| **Linux (x86_64)** | Ubuntu **22.04 / 24.04 LTS**, Debian **12+**, Fedora **38+**, Arch (`glibc >= 2.28`; newer Qt6 `>= 2.34`, ≥ 4 GB RAM) | Ubuntu **20.04**, Debian **11**, antiX / Puppy / < 4 GB RAM with Python **3.9+** | Ubuntu **18.04 & older**, Debian **10 & older**, CentOS/RHEL **7 & older** (Python ≤ 3.7, old `glibc`) |
| **Linux (32-bit / ARM)** | — *(no PySide6 wheels)* | antiX / Debian **i686**, Raspberry Pi OS (Python **3.9+** & `python3-tk`) | Any OS with only Python **≤ 3.8** |
| **Windows** | **Windows 10 (1809+) / 11** (64-bit `x86_64`) | Windows 10/11 (< 4 GB RAM) | **Windows 7, 8, 8.1, XP/Vista, 32-bit Windows** |
| **macOS** | **macOS 14.4+** (newer Qt6 wheels), or **12–13** (pinned older Qt6), Intel & Apple Silicon | Earlier macOS with Python **3.9+** & Tcl/Tk | **macOS 10.15 (Catalina) & older** *(11 Big Sur unsupported by newer PySide6)* |

> [!NOTE]
> On legacy Linux where only Python `< 3.9` is provided, `setup/install.sh` automatically offers a fallback using **uv** to fetch prebuilt Python `3.10` (no compiling required). Modern OSes with Python `3.9+` never trigger `uv`. See [Cross-Platform Matrix](docs/CROSS_PLATFORM.md) for details.

---

## Quick Installation & One-Liners

pyEGClamUI includes an automated, cross-platform bootstrap setup suite ([`setup/README.md`](setup/README.md)) that provisions Python, creates an isolated virtual environment (`.venv`), checks ClamAV, and configures desktop shortcuts automatically.

### 🪟 Windows Setup Options

#### Option A: Standalone Setup Wizard (Recommended for End Users)
Download the latest `pyEGClamUI-v3.3.0-Windows-Setup.exe` installer from [GitHub Releases](https://github.com/EG1DOTIN/pyEGClamUI/releases):

* 🛡️ **Zero False Positives**: Uses official signed Python 3.12 embedded runtime.
* ⚡ **Ultra-Fast Scans**: Automatically configures and launches ClamD resident daemon service (15 ms latency).
* 🖥️ **Full Desktop Integration**: Configures Desktop/Start Menu shortcuts and clean Windows uninstaller.

#### Option B: PowerShell 1-Liner (For Developers & Power Users)
Run in PowerShell (Administrative or standard):
```powershell
powershell -ExecutionPolicy Bypass -Command "Invoke-WebRequest -Uri 'https://raw.githubusercontent.com/EG1DOTIN/pyEGClamUI/main/setup/windows/install.ps1' -OutFile setup.ps1; .\setup.ps1"
```

### 🐧 Linux & 🍎 macOS (Bash 1-Liner)
Run in your terminal:
```bash
curl -sSL https://raw.githubusercontent.com/EG1DOTIN/pyEGClamUI/main/setup/install.sh | bash
```
> [!NOTE]
> When running the script locally from a cloned folder, run **`bash setup/install.sh`** (do **not** pipe `./setup/install.sh | bash`).

### 💻 From Cloned Repository
```bash
git clone https://github.com/EG1DOTIN/pyEGClamUI.git
cd pyEGClamUI

# Run automated master installer (Python 3.9+)
python setup/setup.py --install --start
```

> [!TIP]
> **One-Command Updates**: To update ClamAV virus signatures, ClamAV binaries, and pyEGClamUI all at once, simply run:
> ```bash
> python setup/setup.py --update
> ```

---

### Manual pip Installation (Optional)

```bash
# Debian / Ubuntu prerequisites (if not yet installed):
# sudo apt install -y python3-venv python3-pip libgl1 libegl1 libxkbcommon-x11-0 libxcb-cursor0

python3 -m venv .venv
# Windows:
.venv\Scripts\activate
# Linux/macOS:
source .venv/bin/activate

pip install --upgrade pip setuptools wheel
pip install -e .
```

> [!NOTE]
> **Linux ARM64 (Apple Silicon VMs / Raspberry Pi)**: Pre-compiled PySide6 wheels are not on PyPI for Linux ARM. Install system Qt6 via `sudo apt install python3-pyside6` and create your venv with `python3 -m venv --system-site-packages .venv`.

---

## Clean Uninstallation & One-Liners

Every installation method supports clean removal—you can either choose what to keep interactively (`--uninstall`) or purge everything silently (`--uninstall --purge-all` / `-y`).

### 🪟 Windows Uninstall Options

* **Standalone Setup Wizard**: Open **Settings → Apps → Installed apps → pyEGClamUI → Uninstall** (stops/removes the `clamd` service, autostart entry, logs, and shortcuts automatically).
* **PowerShell 1-Liner (Interactive)**:
  ```powershell
  powershell -ExecutionPolicy Bypass -Command "Invoke-WebRequest -Uri 'https://raw.githubusercontent.com/EG1DOTIN/pyEGClamUI/main/setup/windows/install.ps1' -OutFile uninstall.ps1; .\uninstall.ps1 -Uninstall; Remove-Item uninstall.ps1"
  ```
* **PowerShell 1-Liner (Complete Silent Purge)**:
  ```powershell
  powershell -ExecutionPolicy Bypass -Command "Invoke-WebRequest -Uri 'https://raw.githubusercontent.com/EG1DOTIN/pyEGClamUI/main/setup/windows/install.ps1' -OutFile uninstall.ps1; .\uninstall.ps1 -Uninstall -PurgeAll; Remove-Item uninstall.ps1"
  ```

### 🐧 Linux & 🍎 macOS Uninstall One-Liners

* **Interactive** (asks before deleting settings, logs, quarantine vault, `.venv`, or `clamd` service):
  ```bash
  curl -sSL https://raw.githubusercontent.com/EG1DOTIN/pyEGClamUI/main/setup/install.sh | bash -s -- --uninstall
  ```
* **Complete Silent Purge** (removes shortcuts, autostart, config, data, logs, quarantine, and `.venv`):
  ```bash
  curl -sSL https://raw.githubusercontent.com/EG1DOTIN/pyEGClamUI/main/setup/install.sh | bash -s -- --uninstall --purge-all
  ```

### 💻 From Cloned Repository

```bash
# Interactive removal (safe default — asks before deleting user data or quarantine)
python setup/setup.py --uninstall

# Complete silent purge (removes everything without prompting)
python setup/setup.py --uninstall --purge-all   # or: python setup/setup.py --uninstall -y
```

### 📦 Manual `pip` Uninstall

```bash
pip uninstall pyegclamui
```

> [!WARNING]
> Running `--uninstall --purge-all` permanently deletes your **quarantined threat samples** as well as settings and logs:
> * **Linux**: `~/.config/pyegclamui/`, `~/.local/share/pyegclamui/`, `~/.local/state/pyegclamui/`
> * **macOS**: `~/Library/Application Support/pyEGClamUI/`, `~/Library/Logs/pyEGClamUI/`
> * **Windows**: `%APPDATA%\pyEGClamUI\`, `%LOCALAPPDATA%\pyEGClamUI\`

### Optional: Uninstall Underlying ClamAV Engine

`pyEGClamUI`'s uninstaller leaves the system ClamAV engine intact unless you remove it separately:

| Platform | Command |
| :--- | :--- |
| **Windows (`winget`)** | `winget uninstall Cisco.ClamAV` |
| **Linux (Debian / Ubuntu)** | `sudo apt purge -y clamav clamav-daemon clamav-freshclam` |
| **Linux (Fedora / RHEL)** | `sudo dnf remove -y clamav clamd clamav-update` |
| **Linux (Arch)** | `sudo pacman -Rns clamav` |
| **macOS (Homebrew)** | `brew uninstall clamav` |

---

## Usage

### Launch GUI
```bash
# Automatic Tier Detection (Qt6 for modern systems, Tkinter Lite for 32-bit / <4GB RAM):
pyegclamui
# or short alias:
egclam

# Explicitly launch pyEGClamUI Lite (Tkinter):
pyegclamui --lite
# or standalone command:
pyegclamui-lite

# Explicitly force Qt6 GUI:
pyegclamui --qt
```


### Run from Command Line
```bash
# Quick scan
pyegclamui-scan --quick

# Full system scan
pyegclamui-scan --full

# Scan specific directory
pyegclamui-scan /path/to/folder
```

---

## Prerequisites (ClamAV Engine)

`pyEGClamUI` interfaces with the open-source ClamAV engine on your system:
* **Windows (10 / 11)**: `winget install Cisco.ClamAV` (or use the built-in setup wizard: `pyegclamui-setup --install`)
* **Linux (Ubuntu / Debian / Mint >= 4GB RAM)**: `sudo apt install -y clamav clamav-daemon && sudo freshclam`
* **Linux (antiX / Lightweight / 32-bit < 4GB RAM)**: `sudo apt install -y clamav clamav-freshclam && sudo freshclam`
* **Linux (Fedora / RHEL)**: `sudo dnf install -y clamav clamav-update && sudo freshclam`
* **Linux (Arch Linux)**: `sudo pacman -S --noconfirm clamav && sudo freshclam`
* **Linux (Alpine)**: `sudo apk add --no-cache clamav freshclam && sudo freshclam`
* **macOS**: `brew install clamav && freshclam`

> [!NOTE]
> On systems with **< 4.0 GB RAM** or 32-bit CPUs, `pyEGClamUI` automatically operates in Lite Mode with on-demand `clamscan`, avoiding the heavy `clamd` daemon (~1.5 GB resident RAM) and preventing memory exhaustion.

---

## Documentation & Contributing

Comprehensive technical guides and architectural specifications are available in the [`docs/`](docs/README.md) directory:

* 📖 **[Documentation Index](docs/README.md)** — Architectural blueprints, subsystem guides, and CLI reference.
* 🚀 **[Development & Release Workflow](docs/DEVELOPMENT_WORKFLOW.md)** — Feature branching model, PR quality gates, and staging architecture.
* 🏷️ **[Application Versioning](docs/VERSIONING.md)** — Semantic Versioning, Single Source of Truth, and release runbook.
* 🛡️ **[Security & Privacy Model](docs/SECURITY_MODEL.md)** — Zero-telemetry policy, subprocess parameter isolation, and threat quarantine.

---

## Trademark Notice

**ClamAV®** is a registered trademark of Cisco Systems, Inc.  
`pyEGClamUI` is an independent open-source frontend and is not affiliated with, endorsed by, or sponsored by Cisco Systems, Inc.

---

## License & Attribution

* **License**: GNU General Public License v3.0 or later ([GPL-3.0-or-later](LICENSE))
* **Developed by**: [EG1](https://eg1.in)
