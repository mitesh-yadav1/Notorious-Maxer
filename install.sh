#!/bin/sh
# Notorious maxer - Linux / Android (Termux + proot-distro Debian 13) installer & updater
# Usage:
#   curl -fsSL https://raw.githubusercontent.com/mitesh-yadav1/Notorious-Maxer/main/install.sh | sh

set -eu

REPO_URL="https://github.com/mitesh-yadav1/Notorious-Maxer.git"
TAR_URL="https://github.com/mitesh-yadav1/Notorious-Maxer/archive/refs/heads/main.tar.gz"
NODESOURCE_MAJOR="24"

step() {
  printf '  [%-7s] %s\n' "$1" "$2"
}

die() {
  printf '  [ERROR  ] %s\n' "$1" >&2
  exit 1
}

printf '\n  Notorious maxer - Setup\n'
printf '  ----------------------------------------\n'

# Detect architecture and environment
ARCH="$(uname -m 2>/dev/null || printf 'unknown')"
case "$ARCH" in
  x86_64|amd64|aarch64|arm64) ;;
  *) step "WARN" "Architecture '$ARCH' is not 64-bit x86_64/arm64; Streaming/Watcher native modules may not load." ;;
esac

IS_PLAIN_TERMUX=0
if [ ! -f /etc/debian_version ]; then
  if [ -n "${TERMUX_VERSION:-}" ]; then
    IS_PLAIN_TERMUX=1
  else
    case "${PREFIX:-}" in
      *com.termux*) IS_PLAIN_TERMUX=1 ;;
    esac
  fi
fi

if [ "$IS_PLAIN_TERMUX" -eq 1 ]; then
  step "WARN" "Plain Termux detected. Game Time Endpoint run works, but Streaming and Watcher need Debian 13."
  step "HINT" "Run: pkg install -y proot-distro && proot-distro install debian && proot-distro login debian"
fi

if [ -f /etc/debian_version ]; then
  DEB_VER="$(cat /etc/debian_version 2>/dev/null || printf '')"
  DEB_MAJ="$(printf '%s' "$DEB_VER" | cut -d. -f1)"
  case "$DEB_MAJ" in
    ''|*[!0-9]*) ;;
    *)
      if [ "$DEB_MAJ" -lt 13 ]; then
        step "WARN" "Debian $DEB_VER detected (glibc < 2.38). Streaming WebRTC requires Debian 13 or newer."
      fi
      ;;
  esac
fi

# Privilege prefix for system package installs
PRIV=""
if [ "$(id -u 2>/dev/null || printf '1')" -ne 0 ]; then
  if command -v sudo >/dev/null 2>&1; then
    PRIV="sudo"
  elif command -v doas >/dev/null 2>&1; then
    PRIV="doas"
  fi
fi

run_root() {
  if [ -n "$PRIV" ]; then
    "$PRIV" "$@"
  elif [ "$(id -u 2>/dev/null || printf '1')" -eq 0 ]; then
    "$@"
  else
    return 127
  fi
}

apt_updated=0
ensure_apt_update() {
  if [ "$apt_updated" -eq 0 ]; then
    run_root env DEBIAN_FRONTEND=noninteractive apt-get update
    apt_updated=1
  fi
}

fetch_tarball() {
  _dest="$1"
  _tmp="$(mktemp -d)"
  trap 'rm -rf "$_tmp"' EXIT INT TERM
  if command -v curl >/dev/null 2>&1; then
    curl -fsSL "$TAR_URL" -o "$_tmp/repo.tar.gz"
  elif command -v wget >/dev/null 2>&1; then
    wget -qO "$_tmp/repo.tar.gz" "$TAR_URL"
  else
    rm -rf "$_tmp"
    trap - EXIT INT TERM
    die "Neither curl nor wget was found. Install curl first and re-run."
  fi
  mkdir -p "$_tmp/ext"
  tar -xzf "$_tmp/repo.tar.gz" -C "$_tmp/ext"
  _inner=""
  for _d in "$_tmp/ext"/*; do
    if [ -d "$_d" ]; then
      _inner="$_d"
      break
    fi
  done
  [ -n "$_inner" ] || die "Downloaded archive had no root directory."
  mkdir -p "$_dest"
  cp -R "$_inner"/. "$_dest"/
  rm -rf "$_tmp"
  trap - EXIT INT TERM
}

# 1. Resolve target directory & install / update project
CUR_DIR="$(pwd)"
if [ -f "$CUR_DIR/NotoriousMaxer.py" ] && [ -f "$CUR_DIR/Streamer/package.json" ]; then
  INSTALL_DIR="$CUR_DIR"
elif [ -n "${NOTORIOUS_MAXER_DIR:-}" ]; then
  INSTALL_DIR="$NOTORIOUS_MAXER_DIR"
else
  INSTALL_DIR="$HOME/notorious-maxer"
fi

if [ -f "$INSTALL_DIR/NotoriousMaxer.py" ] && [ -f "$INSTALL_DIR/Streamer/package.json" ]; then
  if [ -n "${NOTORIOUS_SKIP_UPDATE:-}" ]; then
    step "OK" "Project already present at $INSTALL_DIR - skipping update"
  elif [ -d "$INSTALL_DIR/.git" ] && command -v git >/dev/null 2>&1; then
    if [ -z "$(git -C "$INSTALL_DIR" status --porcelain --untracked-files=no 2>/dev/null || true)" ]; then
      step "UPDATE" "Updating $INSTALL_DIR via git pull..."
      if git -C "$INSTALL_DIR" pull --ff-only >/dev/null 2>&1; then
        step "OK" "Project updated at $INSTALL_DIR (credentials and stats kept)"
      else
        step "WARN" "Could not pull updates right now; keeping existing files at $INSTALL_DIR"
      fi
    else
      step "OK" "Project already present at $INSTALL_DIR (local changes kept)"
    fi
  elif [ "$INSTALL_DIR" != "$CUR_DIR" ]; then
    step "UPDATE" "Updating $INSTALL_DIR (credentials and stats kept)..."
    fetch_tarball "$INSTALL_DIR"
    step "OK" "Project updated at $INSTALL_DIR"
  else
    step "OK" "Project already present at $INSTALL_DIR - skipping download"
  fi
else
  step "FETCH" "Installing project to $INSTALL_DIR..."
  _empty=0
  if [ ! -d "$INSTALL_DIR" ] || [ -z "$(ls -A "$INSTALL_DIR" 2>/dev/null || true)" ]; then
    _empty=1
  fi
  if [ "$_empty" -eq 1 ] && command -v git >/dev/null 2>&1; then
    git clone --depth 1 "$REPO_URL" "$INSTALL_DIR"
  else
    fetch_tarball "$INSTALL_DIR"
  fi
  [ -f "$INSTALL_DIR/NotoriousMaxer.py" ] || die "NotoriousMaxer.py not found in $INSTALL_DIR after download."
  step "OK" "Project downloaded to $INSTALL_DIR"
fi

# 2. Check / install Python 3.9+ and virtualenv
has_python39() {
  command -v python3 >/dev/null 2>&1 &&
    python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 9) else 1)' >/dev/null 2>&1
}

if has_python39; then
  PY_VER="$(python3 -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])')"
  step "OK" "Python $PY_VER already installed - skipping"
else
  if command -v apt-get >/dev/null 2>&1; then
    step "INSTALL" "Installing Python 3 via apt..."
    ensure_apt_update
    run_root env DEBIAN_FRONTEND=noninteractive apt-get install -y python3 python3-venv python3-pip
  elif [ "$IS_PLAIN_TERMUX" -eq 1 ] && command -v pkg >/dev/null 2>&1; then
    step "INSTALL" "Installing Python via pkg..."
    pkg install -y python
  else
    die "Python 3.9+ is required. Install python3 (and python3-venv on Debian/Ubuntu) and re-run."
  fi
  has_python39 || die "Python 3.9+ still not found after installation."
  PY_VER="$(python3 -c 'import sys; print("%d.%d.%d" % sys.version_info[:3])')"
  step "OK" "Installed Python $PY_VER"
fi

PY="python3"
if [ "$IS_PLAIN_TERMUX" -eq 0 ]; then
  VENV_PY="$INSTALL_DIR/.venv/bin/python"
  if [ ! -x "$VENV_PY" ]; then
    step "VENV" "Creating Python virtual environment (.venv)..."
    if ! python3 -m venv "$INSTALL_DIR/.venv" >/dev/null 2>&1; then
      if command -v apt-get >/dev/null 2>&1; then
        step "INSTALL" "Installing python3-venv via apt..."
        ensure_apt_update
        run_root env DEBIAN_FRONTEND=noninteractive apt-get install -y python3-venv
        rm -rf "$INSTALL_DIR/.venv"
        python3 -m venv "$INSTALL_DIR/.venv"
      else
        step "WARN" "Could not create .venv (python3-venv missing); falling back to system python3."
      fi
    fi
  else
    step "OK" "Python .venv already exists - skipping"
  fi
  if [ -x "$VENV_PY" ]; then
    PY="$VENV_PY"
  fi
fi

# 3. Check / install Python packages (requirements.txt)
py_deps_ok() {
  "$PY" -c "import importlib.metadata as md, re, sys, websockets, davey; assert hasattr(davey.DaveSession, 'prepare_transition'); assert tuple(int(p) for p in re.findall(r'\d+', md.version('davey'))[:2]) >= (0, 2); (sys.version_info < (3, 10) or __import__('truststore'))" >/dev/null 2>&1
}

if [ "$IS_PLAIN_TERMUX" -eq 1 ]; then
  if "$PY" -c "import websockets" >/dev/null 2>&1; then
    step "OK" "Python websockets already satisfied - skipping"
  else
    step "PIP" "Installing websockets (davey requires proot-distro Debian)..."
    "$PY" -m pip install websockets --disable-pip-version-check
  fi
elif py_deps_ok; then
  step "OK" "Python packages (websockets, davey, truststore) already satisfied - skipping"
else
  if ! "$PY" -m pip --version >/dev/null 2>&1; then
    step "PIP" "Bootstrapping pip..."
    "$PY" -m ensurepip --upgrade
  fi
  step "PIP" "Installing Python packages from requirements.txt..."
  "$PY" -m pip install -r "$INSTALL_DIR/requirements.txt" --disable-pip-version-check
  step "OK" "Python packages installed"
fi

# 4. Check / install Streaming dependencies (Node >= 22.18, ffmpeg libx264, card font, npm deps)
node_ok() {
  command -v node >/dev/null 2>&1 && command -v npm >/dev/null 2>&1 || return 1
  _nv="$(node --version 2>/dev/null || printf '')"
  node -e "const m=process.argv[1].match(/^v(\d+)\.(\d+)/); process.exit(m && (+m[1]>22 || (+m[1]===22 && +m[2]>=18)) ? 0 : 1)" "$_nv" >/dev/null 2>&1
}

ffmpeg_ok() {
  _ff="${FFMPEG_PATH:-}"
  if [ -z "$_ff" ]; then
    _ff="$(command -v ffmpeg 2>/dev/null || printf '')"
  fi
  [ -n "$_ff" ] && [ -x "$_ff" ] || return 1
  "$_ff" -version >/dev/null 2>&1 || return 1
  "$_ff" -hide_banner -encoders 2>/dev/null | grep -Eq '[[:space:]]libx264[[:space:]]'
}

if [ "$IS_PLAIN_TERMUX" -eq 0 ] && [ -z "${NOTORIOUS_SKIP_STREAM_DEPS:-}" ]; then
  NEED_NODE=0
  NEED_FF=0
  NEED_FONT=0

  if node_ok; then
    step "OK" "Node.js $(node --version) already installed - skipping"
  else
    NEED_NODE=1
  fi

  if ffmpeg_ok; then
    _ff_show="${FFMPEG_PATH:-$(command -v ffmpeg)}"
    step "OK" "ffmpeg already installed with libx264 ($_ff_show) - skipping"
  else
    NEED_FF=1
  fi

  if [ -f /etc/debian_version ] && [ ! -f /usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf ]; then
    NEED_FONT=1
  fi

  if [ "$NEED_NODE" -eq 1 ] || [ "$NEED_FF" -eq 1 ] || [ "$NEED_FONT" -eq 1 ]; then
    if command -v apt-get >/dev/null 2>&1; then
      if [ "$(id -u)" -eq 0 ] || [ -n "$PRIV" ]; then
        ensure_apt_update
        if [ "$NEED_NODE" -eq 1 ]; then
          step "INSTALL" "Installing Node.js ${NODESOURCE_MAJOR}.x via NodeSource..."
          run_root env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends curl ca-certificates
          run_root bash -c "set -euo pipefail; curl -fsSL https://deb.nodesource.com/setup_${NODESOURCE_MAJOR}.x | bash -"
          run_root env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends nodejs
        fi
        if [ "$NEED_FF" -eq 1 ]; then
          step "INSTALL" "Installing ffmpeg via apt..."
          run_root env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends ffmpeg
        fi
        if [ "$NEED_FONT" -eq 1 ]; then
          step "INSTALL" "Installing fonts-dejavu-core for stream card..."
          run_root env DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends fonts-dejavu-core || true
        fi
      else
        step "WARN" "Root/sudo needed to install missing streaming packages (Node.js / ffmpeg)."
      fi
    else
      step "WARN" "Automatic system install here supports apt; install missing Node.js 22.18+ / ffmpeg manually (or start Streaming inside nmx)."
    fi
  fi

  if node_ok; then
    STREAMER_DIR="$INSTALL_DIR/Streamer"
    if node -e "const fs=require('fs'),p=require('path'),d=process.argv[1];const pkg=JSON.parse(fs.readFileSync(p.join(d,'package.json'),'utf8'));for(const [k,v] of Object.entries(pkg.dependencies||{})){const f=p.join(d,'node_modules',k,'package.json');const got=JSON.parse(fs.readFileSync(f,'utf8')).version;if(got!==String(v).replace(/^[\^~=]+/,''))process.exit(1);}" "$STREAMER_DIR" >/dev/null 2>&1; then
      step "OK" "Streamer npm packages already satisfied - skipping"
    else
      step "NPM" "Installing Streamer dependencies in $STREAMER_DIR..."
      npm install --prefix "$STREAMER_DIR" --no-audit --no-fund
      step "OK" "Streamer npm packages installed"
    fi
  else
    step "WARN" "Node.js 22.18+ not ready yet; Skipping Streamer npm install."
  fi
fi

# 5. Create nmx shortcut (avoids GNU binutils 'nm')
if [ -d /usr/local/bin ] && [ -w /usr/local/bin ]; then
  SHORTCUT="/usr/local/bin/nmx"
else
  mkdir -p "$HOME/.local/bin"
  SHORTCUT="$HOME/.local/bin/nmx"
fi

cat > "$SHORTCUT" <<EOF
#!/bin/sh
cd "$INSTALL_DIR" || exit 1
exec "$PY" NotoriousMaxer.py "\$@"
EOF
chmod +x "$SHORTCUT"
step "OK" "Shortcut installed: $SHORTCUT (run: nmx)"

printf '\n  Setup complete! Project directory: %s\n' "$INSTALL_DIR"
printf '  Menu shortcut : nmx\n'
printf '  Direct stream : cd "%s/Streamer" && node Streamer.js\n\n' "$INSTALL_DIR"

case "$SHORTCUT" in
  "$HOME/.local/bin/"*)
    case ":${PATH:-}:" in
      *":$HOME/.local/bin:"*) ;;
      *) step "HINT" "Add \$HOME/.local/bin to your PATH to run 'nmx' directly." ;;
    esac
    ;;
esac

if [ -z "${NOTORIOUS_NO_LAUNCH:-}" ] && [ -z "${CI:-}" ] && [ -t 1 ] && [ -r /dev/tty ] && [ -w /dev/tty ]; then
  printf '  Start Notorious maxer now? [Y/n] ' >/dev/tty
  IFS= read -r _ans </dev/tty || _ans="n"
  case "$_ans" in
    ''|[yY]*)
      cd "$INSTALL_DIR"
      exec "$PY" NotoriousMaxer.py </dev/tty
      ;;
  esac
fi
