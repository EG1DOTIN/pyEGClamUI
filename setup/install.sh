#!/usr/bin/env bash
# ==============================================================================
# pyEGClamUI - Linux & macOS 1-Liner Bootstrap Installer & Updater
# ==============================================================================
# Usage:
#   curl -sSL https://raw.githubusercontent.com/EG1DOTIN/pyEGClamUI/main/setup/install.sh | bash
#   or from cloned folder:
#   bash setup/install.sh [--install] [--update] [--check] [--uninstall] [--purge-all]
# ==============================================================================

set -e

# Terminal formatting
BOLD="\033[1m"
GREEN="\033[92m"
CYAN="\033[96m"
YELLOW="\033[93m"
RED="\033[91m"
RESET="\033[0m"

echo -e "\n${CYAN}${BOLD}======================================================${RESET}"
echo -e "${CYAN}${BOLD}   pyEGClamUI Linux / macOS Bootstrap Installer       ${RESET}"
echo -e "${CYAN}${BOLD}======================================================${RESET}\n"

# 1. Determine Project Directory
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" 2>/dev/null && pwd || echo "")"
if [ -n "$SCRIPT_DIR" ] && [ -f "$SCRIPT_DIR/setup.py" ] && [ -d "$SCRIPT_DIR/../src/pyegclamui" ]; then
    PROJECT_ROOT="$(dirname "$SCRIPT_DIR")"
elif [ -n "$SCRIPT_DIR" ] && [ -f "$SCRIPT_DIR/../setup.py" ] && [ -d "$SCRIPT_DIR/../../src/pyegclamui" ]; then
    PROJECT_ROOT="$(cd "$SCRIPT_DIR/../.." 2>/dev/null && pwd || echo "")"
elif [ -f "./setup/setup.py" ] && [ -d "./src/pyegclamui" ]; then
    PROJECT_ROOT="$(pwd)"
elif [ -f "../setup/setup.py" ] && [ -d "../src/pyegclamui" ]; then
    PROJECT_ROOT="$(cd .. 2>/dev/null && pwd || echo "")"
else
    TARGET_DIR="$HOME/pyEGClamUI"
    echo -e "${CYAN}[*] Bootstrapping pyEGClamUI in: $TARGET_DIR${RESET}"
    if [ ! -d "$TARGET_DIR" ]; then
        if command -v git &>/dev/null; then
            git clone https://github.com/EG1DOTIN/pyEGClamUI.git "$TARGET_DIR"
            PROJECT_ROOT="$TARGET_DIR"
        else
            echo -e "${RED}[!] Git is required to download the repository. Please install git.${RESET}"
            exit 1
        fi
    else
        PROJECT_ROOT="$TARGET_DIR"
    fi
fi

cd "$PROJECT_ROOT"

# 2. Verify Python 3.9+ (check versioned binaries first so newer side-by-side installs work)
find_supported_python() {
    for cmd in python3.13 python3.12 python3.11 python3.10 python3.9 python3 python \
        /opt/homebrew/bin/python3 /usr/local/bin/python3; do
        if command -v "$cmd" &>/dev/null; then
            VER=$("$cmd" -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>/dev/null || true)
            MAJOR=$(echo "$VER" | cut -d. -f1)
            MINOR=$(echo "$VER" | cut -d. -f2)
            if [ "$MAJOR" = "3" ]; then
                case "$MINOR" in
                    ''|*[!0-9]*) continue ;;
                esac
                if [ "$MINOR" -ge 9 ]; then
                    echo "$cmd"
                    return 0
                fi
            fi
        fi
    done
    return 1
}

PYTHON_BIN="$(find_supported_python || true)"
USED_UV_PYTHON=0

if [ -z "$PYTHON_BIN" ]; then
    FOUND_VER="$(python3 --version 2>/dev/null || python --version 2>/dev/null || echo 'none')"
    echo -e "${YELLOW}[!] Python 3.9+ was not detected (found: ${FOUND_VER}).${RESET}"
    if command -v apt-get &>/dev/null; then
        echo -e "${CYAN}[*] Installing Python3, venv, and build tools via apt (requires sudo)...${RESET}"
        sudo apt-get update && sudo apt-get install -y python3 python3-venv python3-pip python3-dev build-essential
    elif command -v dnf &>/dev/null; then
        echo -e "${CYAN}[*] Installing Python3 via dnf...${RESET}"
        sudo dnf install -y python3 python3-pip python3-devel gcc
    elif command -v pacman &>/dev/null; then
        echo -e "${CYAN}[*] Installing Python3 via pacman...${RESET}"
        sudo pacman -S --noconfirm python python-pip base-devel
    elif [[ "$OSTYPE" == "darwin"* ]]; then
        if command -v brew &>/dev/null; then
            echo -e "${CYAN}[*] Installing Python3 via Homebrew...${RESET}"
            brew install python
        else
            echo -e "${RED}[X] Python 3.9+ or Homebrew is required on macOS.${RESET}"
            echo -e "${CYAN}[*] Please install Python from https://www.python.org or install Homebrew via https://brew.sh${RESET}"
            exit 1
        fi
    elif command -v brew &>/dev/null; then
        echo -e "${CYAN}[*] Installing Python3 via Homebrew...${RESET}"
        brew install python
    fi

    # Re-verify after package manager install (older distros like Ubuntu 18.04 stay on 3.6)
    PYTHON_BIN="$(find_supported_python || true)"
    if [ -z "$PYTHON_BIN" ]; then
        FINAL_VER="$(python3 --version 2>/dev/null || python --version 2>/dev/null || echo 'none')"
        echo -e "${YELLOW}[!] OS only provides ${FINAL_VER}; Python 3.9+ is required.${RESET}"

        # Rare-case fallback for legacy OSes (e.g., EOL Ubuntu 18.04 / Debian 10):
        # use prebuilt Python 3.10 via uv (no compiling required). Never runs on modern OSes.
        find_uv_bin() {
            for uv_cand in uv "$HOME/.local/bin/uv" "$HOME/.cargo/bin/uv"; do
                if command -v "$uv_cand" &>/dev/null; then
                    command -v "$uv_cand"
                    return 0
                fi
            done
            return 1
        }

        UV_BIN="$(find_uv_bin || true)"
        if [ -z "$UV_BIN" ] && command -v curl &>/dev/null; then
            echo -e "${CYAN}[*] Fallback: installing uv to fetch prebuilt Python 3.10 (no compiling)...${RESET}"
            if curl -LsSf https://astral.sh/uv/install.sh | sh; then
                UV_BIN="$(find_uv_bin || true)"
            fi
        fi

        if [ -n "$UV_BIN" ]; then
            echo -e "${CYAN}[*] Installing prebuilt Python 3.10 via uv ($UV_BIN)...${RESET}"
            if "$UV_BIN" python install 3.10; then
                UV_PY="$("$UV_BIN" python find 3.10 2>/dev/null || true)"
                if [ -n "$UV_PY" ] && [ -x "$UV_PY" ]; then
                    PYTHON_BIN="$UV_PY"
                    USED_UV_PYTHON=1
                    echo -e "${GREEN}[+] Prebuilt Python ready via uv: $($PYTHON_BIN --version)${RESET}"
                    echo -e "${CYAN}[*] Provisioning .venv via uv (--seed --clear)...${RESET}"
                    "$UV_BIN" venv --seed --clear --python "$PYTHON_BIN" "$PROJECT_ROOT/.venv" || true
                    echo -e "${YELLOW}[!] Note: Older OS libraries (e.g., glibc 2.27 on Ubuntu 18.04) may run in Lite/CLI mode instead of Qt6.${RESET}"
                fi
            fi
        fi

        if [ -z "$PYTHON_BIN" ]; then
            echo -e "${RED}[X] Python 3.9 or higher is required, but your OS only provides: ${FINAL_VER}.${RESET}"
            echo -e "${YELLOW}[*] Aborting before installing ClamAV or GUI libraries.${RESET}"
            echo -e "${CYAN}    Recommended: upgrade to a supported OS (Ubuntu 22.04 / 24.04 LTS, Debian 12+, Fedora 38+).${RESET}"
            echo -e "${CYAN}    Legacy Linux workaround (no compiling):${RESET}"
            echo -e "      curl -LsSf https://astral.sh/uv/install.sh | sh"
            echo -e "      uv python install 3.10 && uv venv --seed --python 3.10 .venv"
            echo -e "      bash setup/install.sh"
            exit 1
        fi
    fi
fi

# Linux-Specific Verification: ensure python3-venv, build tools, and Qt6 GUI libraries are present
if [[ "$OSTYPE" == "linux"* ]]; then
    if command -v apt-get &>/dev/null; then
        PY_MINOR_VER="$("$PYTHON_BIN" -c 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")' 2>/dev/null || echo "")"
        # Check if venv and ensurepip work (skip apt python*-venv when using uv-managed Python)
        if [ "$USED_UV_PYTHON" -eq 0 ] && ! "$PYTHON_BIN" -c "import venv, ensurepip" &>/dev/null; then
            echo -e "${YELLOW}[!] Installing required venv and build tools via apt (requires sudo)...${RESET}"
            sudo apt-get update
            if [ -n "$PY_MINOR_VER" ]; then
                sudo apt-get install -y "python${PY_MINOR_VER}-venv" python3-pip "python${PY_MINOR_VER}-dev" build-essential \
                    || sudo apt-get install -y python3-venv python3-pip python3-dev build-essential
            else
                sudo apt-get install -y python3-venv python3-pip python3-dev build-essential
            fi
        fi

        # Check Qt6 runtime shared libraries
        MISSING_QT_LIBS=""
        for pkg in libgl1 libegl1 libxkbcommon-x11-0 libdbus-1-3 libxcb-cursor0; do
            if ! dpkg -s "$pkg" &>/dev/null; then
                MISSING_QT_LIBS="$MISSING_QT_LIBS $pkg"
            fi
        done
        if [ -n "$MISSING_QT_LIBS" ]; then
            echo -e "${CYAN}[*] Installing Qt6/PySide6 system GUI libraries via apt...${RESET}"
            sudo apt-get install -y $MISSING_QT_LIBS || echo -e "${YELLOW}[!] Warning: Some Qt libraries could not be auto-installed. PySide6 will rely on system defaults.${RESET}"
        fi

        # Check Tkinter availability for pyEGClamUI Lite GUI (skip apt when uv bundles Tcl/Tk)
        if [ "$USED_UV_PYTHON" -eq 0 ] && ! "$PYTHON_BIN" -c "import tkinter" &>/dev/null; then
            echo -e "${CYAN}[*] Installing Tkinter for pyEGClamUI Lite GUI...${RESET}"
            if [ -n "$PY_MINOR_VER" ]; then
                sudo apt-get install -y "python${PY_MINOR_VER}-tk" \
                    || sudo apt-get install -y python3-tk \
                    || echo -e "${YELLOW}[!] Warning: python3-tk could not be auto-installed.${RESET}"
            else
                sudo apt-get install -y python3-tk || echo -e "${YELLOW}[!] Warning: python3-tk could not be auto-installed.${RESET}"
            fi
        fi

        # Check for 32-bit architecture (antiX / Debian i386/i686)
        ARCH=$(dpkg --print-architecture 2>/dev/null || uname -m)
        if [[ "$ARCH" == *"i386"* || "$ARCH" == *"i686"* ]]; then
            echo -e "${YELLOW}[!] 32-bit architecture detected ($ARCH).${RESET}"
            echo -e "${GREEN}[+] pyEGClamUI Lite (Tkinter GUI) is qualified and ready for this machine.${RESET}"
        fi

        # Check ClamAV antivirus engine availability
        if ! command -v clamscan &>/dev/null; then
            echo -e "${CYAN}[*] Installing ClamAV antivirus engine via apt...${RESET}"
            ARCH=$(dpkg --print-architecture 2>/dev/null || uname -m)
            MEM_KB=$(grep MemTotal /proc/meminfo 2>/dev/null | awk '{print $2}' || echo "0")
            if [[ "$ARCH" == *"i386"* || "$ARCH" == *"i686"* || "$MEM_KB" -lt 3932160 ]]; then
                echo -e "${YELLOW}[!] Low-RAM or 32-bit system detected. Installing standalone ClamAV...${RESET}"
                sudo apt-get install -y clamav clamav-freshclam || sudo apt-get install -y clamav || echo -e "${YELLOW}[!] Warning: ClamAV could not be auto-installed via apt.${RESET}"
            else
                sudo apt-get install -y clamav clamav-daemon || sudo apt-get install -y clamav clamav-freshclam || sudo apt-get install -y clamav || echo -e "${YELLOW}[!] Warning: ClamAV could not be auto-installed via apt.${RESET}"
            fi
        fi
    elif command -v dnf &>/dev/null; then
        if ! "$PYTHON_BIN" -c "import venv, ensurepip" &>/dev/null; then
            sudo dnf install -y python3-devel gcc mesa-libGL libxkbcommon-x11 xcb-util-cursor python3-tkinter || true
        fi
        if ! "$PYTHON_BIN" -c "import tkinter" &>/dev/null; then
            sudo dnf install -y python3-tkinter || true
        fi
        if ! command -v clamscan &>/dev/null; then
            MEM_KB=$(grep MemTotal /proc/meminfo 2>/dev/null | awk '{print $2}' || echo "0")
            if [ "$MEM_KB" -lt 3932160 ]; then
                sudo dnf install -y clamav clamav-update || true
            else
                sudo dnf install -y clamav clamd clamav-update || sudo dnf install -y clamav clamav-update || true
            fi
        fi
    elif command -v pacman &>/dev/null; then
        if ! "$PYTHON_BIN" -c "import venv, ensurepip" &>/dev/null; then
            sudo pacman -S --noconfirm --needed base-devel libxkbcommon-x11 xcb-util-cursor tk || true
        fi
        if ! "$PYTHON_BIN" -c "import tkinter" &>/dev/null; then
            sudo pacman -S --noconfirm --needed tk || true
        fi
        if ! command -v clamscan &>/dev/null; then
            sudo pacman -S --noconfirm --needed clamav || true
        fi
    fi
elif [[ "$OSTYPE" == "darwin"* ]]; then
    # macOS: auto-install ClamAV via Homebrew if missing (after Python 3.9+ verified)
    if ! command -v clamscan &>/dev/null && [ ! -x /opt/homebrew/bin/clamscan ] && [ ! -x /usr/local/bin/clamscan ]; then
        if command -v brew &>/dev/null; then
            echo -e "${CYAN}[*] Installing ClamAV antivirus engine via Homebrew...${RESET}"
            brew install clamav || echo -e "${YELLOW}[!] Warning: ClamAV could not be auto-installed via Homebrew.${RESET}"
        fi
    fi
fi

echo -e "${GREEN}[+] Python environment verified: $($PYTHON_BIN --version)${RESET}"

# 3. Hand off to setup.py
"$PYTHON_BIN" "$PROJECT_ROOT/setup/setup.py" "$@"

# 4. Ensure terminal CLI command wrappers are available in system PATH
if [ -d "$HOME/.local/bin" ]; then
    CLI_BINARIES="pyegclamui egclam pyclamui pyegclamui-lite pyclamui-lite pyegclamui-scan pyegclamui-setup"

    # Try copying to /usr/local/bin for immediate system-wide availability in all terminal sessions
    if [ -w "/usr/local/bin" ]; then
        for b in $CLI_BINARIES; do
            if [ -f "$HOME/.local/bin/$b" ]; then
                cp -f "$HOME/.local/bin/$b" "/usr/local/bin/$b" 2>/dev/null && chmod +x "/usr/local/bin/$b" 2>/dev/null || true
            fi
        done
        echo -e "${GREEN}[+] Installed system-wide CLI commands in /usr/local/bin${RESET}"
    elif command -v sudo &>/dev/null && sudo -n true 2>/dev/null; then
        for b in $CLI_BINARIES; do
            if [ -f "$HOME/.local/bin/$b" ]; then
                sudo cp -f "$HOME/.local/bin/$b" "/usr/local/bin/$b" 2>/dev/null && sudo chmod +x "/usr/local/bin/$b" 2>/dev/null || true
            fi
        done
        echo -e "${GREEN}[+] Installed system-wide CLI commands in /usr/local/bin${RESET}"
    fi

    # Ensure ~/.local/bin is in PATH for user shell profiles (Linux + macOS)
    if [[ ":$PATH:" != *":$HOME/.local/bin:"* ]]; then
        if [[ "$OSTYPE" == "darwin"* ]]; then
            for profile in "$HOME/.zshrc" "$HOME/.bash_profile" "$HOME/.bashrc"; do
                if [ -f "$profile" ] && ! grep -q 'HOME/.local/bin' "$profile"; then
                    echo 'export PATH="$HOME/.local/bin:$PATH"' >> "$profile"
                fi
            done
        else
            if [ -f "$HOME/.bashrc" ] && ! grep -q 'HOME/.local/bin' "$HOME/.bashrc"; then
                echo 'export PATH="$HOME/.local/bin:$PATH"' >> "$HOME/.bashrc"
            fi
        fi
    fi
fi
