# Notorious maxer

Local, privacy-focused Discord badge leveling CLI for **Game Time**, **Game Variety**, and **Go Live Streaming**.

All connections go directly to official Discord endpoints (`discord.com`, `cdn.discordapp.com`, `gateway.discord.gg`, `*.discord.media`). No third-party property APIs, no GitHub login/star/follow gates, no forced server joins, no Rich Presence broadcasts, and no alt-account profile/bio modifications.

## Features

- **Game Time**:
  - **Stand-ins (recommended on PC)**: Launches lightweight local stand-in processes named after detectable games while Discord (official desktop app or supported clients like Vesktop/Equibop/Legcord/ArmCord/WebCord with arRPC enabled) is running.
  - **Mobile Stand-ins (Termux / Android)**: Zero-dependency Node.js 22+ 1x real-time Game Time idler (`GameTime/StandInsTermux.js`) with wake lock, resilient gateway resume, and per-account state.
  - **Endpoint run**: Submits batched game telemetry directly to Discord (manual or scheduled daily via Windows Task Scheduler / Linux `cron`).
- **Game Variety**: Iterates across Discord's detectable games catalog.
- **Streaming**: Runs a real Go Live stream in a chosen voice channel via `Streamer/Streamer.js` (Node.js + `ffmpeg`), optionally looping `Streamer/assets/video.mp4` behind the local stream card. Runs inline in the current terminal on Termux/headless Linux if no second terminal window is available.
- **Start Watcher**: Launches `Watcher/stream_watcher.py` on an alt account so stream hours count while someone watches in the voice channel (your alt's bio and custom status stay untouched).
- **Void Badge**: Shows your Orb balance, current tier, and recommended throw with a gradient progress bar, and **preselects `Cancel`** before spending Orbs (cannot be recovered once sent).
- **Inspect Discord Profile & Badges**: Displays equipped profile badges and badge tier progress.
- **Multi-account support**: Switch or add accounts with encrypted local secret storage (Windows DPAPI + user ACL via `icacls`, or Linux `secret-tool` desktop keyring).

## Requirements

- **Python 3.9+** (`Python 3.11+` x64 recommended on Windows for the `davey` DAVE E2EE library used by the Watcher)
- **Python packages** (`requirements.txt`):
  ```sh
  pip install -r requirements.txt
  ```
- **For Streaming**:
  - 64-bit OS (`x86_64` or `arm64`)
  - **Node.js 22.18+** with `npm`
  - Release build of **ffmpeg** with `libx264` on `PATH` (or set `FFMPEG_PATH`)
  - Missing Node.js/ffmpeg and npm dependencies (`Streamer/package.json`) can be installed automatically when launching Streaming.

## Quick Start

### Windows (One-Command Setup)
Open a **normal (non-admin) PowerShell** window and run:
```powershell
irm https://raw.githubusercontent.com/mitesh-yadav1/Notorious-Maxer/main/install.ps1 | iex
```
This installs Notorious maxer to `%USERPROFILE%\notorious-maxer` (or uses the current folder if already cloned) and checks Python (`>=3.9`), `requirements.txt`, Node.js (`>=22.18`), `ffmpeg` (`libx264`), and `Streamer` packages — skipping anything already satisfied without reinstalling.

### Linux / Android (Termux + Debian 13)
```sh
curl -fsSL https://raw.githubusercontent.com/mitesh-yadav1/Notorious-Maxer/main/install.sh | sh
```
Creates a `.venv`, installs only missing requirements (Python packages, Node.js `>=22.18`, `ffmpeg`, `fonts-dejavu-core`, and `Streamer` npm packages), and adds the `nmx` shortcut. Existing logins and stats are kept when re-run to update.

For full Android phone setup (Termux from F-Droid, `proot-distro` Debian 13, wakelock, and running `Streamer.js`), see [docs/android.md](docs/android.md).

### Manual Setup (Windows / Linux / macOS)

1. Clone the repository and install Python dependencies:
   ```sh
   pip install -r requirements.txt
   ```
2. Run the main menu:
   - **Windows**:
     ```powershell
     py -3 NotoriousMaxer.py
     ```
   - **Linux / macOS**:
     ```sh
     python3 NotoriousMaxer.py
     ```
3. Paste your Discord account token and cookie when prompted. Credentials are saved locally in `session.json` (protected via Windows DPAPI or Linux keyring) and are ignored by Git.

## Standalone Tools

- **Game Time daily runner**:
  ```sh
  python GameTime/GameTime.py --run
  python GameTime/GameTime.py --status
  python GameTime/GameTime.py --install --at 09:00
  python GameTime/GameTime.py --remove
  ```
- **Alt-account Stream Watcher**:
  ```sh
  python Watcher/stream_watcher.py <streaming_user_id>
  ```
- **Go Live Streamer**:
  ```sh
  cd Streamer && npm install && node Streamer.js
  ```

## Security Notes

- `session.json`, `accounts/`, `Watcher/watcher_session.json`, `Streamer/streamertoken2.json`, and `*.log` files are excluded in `.gitignore`. Never commit or share them.
- Using user tokens for automated activity violates Discord's Terms of Service. Use at your own risk.
