# Notorious maxer on Android (Termux + Debian 13)

Yes — you can run **Notorious maxer** inside **Debian 13** under Termux (`proot-distro`) on a 64-bit Android phone.

> **Important:** Install Termux from **F-Droid**, not the Google Play Store (the Play Store build is outdated and breaks packages).  
> In plain Termux (without Debian), only **Game Time (Endpoint run)** works — **Streaming** and **Watcher** require Debian 13 (`glibc >= 2.38`).

---

## One-time setup

Paste one line at a time, check it stayed on one line, then press Enter.

### 1. In Termux
```sh
pkg upgrade -y
pkg install -y proot-distro
proot-distro install debian
proot-distro login debian
```

### 2. Inside Debian — verify version
```sh
cat /etc/debian_version
```
It should start with `13`.

> If it shows `12`, `node-datachannel` (used by Streaming) will fail because Debian 12 ships glibc `2.36` (`< 2.38`). Reinstall with the current `proot-distro` (`pkg upgrade -y && proot-distro remove debian && proot-distro install debian`).

### 3. Install Notorious maxer & dependencies
```sh
apt update
apt install -y curl python3-venv
curl -fsSL https://raw.githubusercontent.com/mitesh-yadav1/Notorious-Maxer/main/install.sh | sh
```
What this does (without reinstalling anything already satisfied):
- Installs Notorious maxer to `~/notorious-maxer` (or updates cleanly while keeping your saved login, accounts, and streamed hours).
- Creates `.venv` and installs `requirements.txt` (`websockets`, `davey`, `truststore`).
- Installs Node.js `24.x` (`>= 22.18`), `ffmpeg` (`libx264`), `fonts-dejavu-core` (for the local stream card), and `Streamer` npm packages.
- Creates the `nmx` shortcut at `/usr/local/bin/nmx`.

*(If you only want Game Time Endpoint run without Node.js/ffmpeg, run: `curl -fsSL https://raw.githubusercontent.com/mitesh-yadav1/Notorious-Maxer/main/install.sh | NOTORIOUS_SKIP_STREAM_DEPS=1 sh`.)*

---

## Running Notorious maxer

Open the main menu anytime inside Debian with:
```sh
nmx
```

### First Streaming run
In `proot-distro` Debian (no desktop terminal emulator), run the streamer directly in a Termux session:
1. Swipe in from the left edge of Termux -> **New session**.
2. Log into Debian and start the streamer:
   ```sh
   proot-distro login debian
   cd ~/notorious-maxer/Streamer
   node Streamer.js
   ```
3. Paste your account token when asked once (saved locally to `Streamer/streamertoken2.json`).
4. Pick a streaming mode with ↑ ↓ and press Enter.
5. Pick a voice channel from your server list (your own private server + an alt running `Start Watcher` avoids crowded-channel stream drops).

### After that
- Open Termux -> `proot-distro login debian` -> `cd ~/notorious-maxer/Streamer && node Streamer.js`
- Pull down the Termux notification -> tap **Acquire wakelock** so Android does not sleep or kill the session.
- To stop cleanly, type `end` and press Enter (or `Ctrl+C`).

---

## Update

Stop any running stream with `end`, then inside Debian run:
```sh
curl -fsSL https://raw.githubusercontent.com/mitesh-yadav1/Notorious-Maxer/main/install.sh | sh
```
Your saved credentials (`session.json`, `accounts/`, `Watcher/watcher_session.json`, `Streamer/streamertoken2.json`), custom video (`Streamer/assets/`), and streamed hours (`Streamer/streamer_stats.json`) stay untouched.

---

## Troubleshooting slow `apt` downloads

If `deb.debian.org` crawls (e.g. `15–70 kB/s` on a fast connection):
- Force IPv4 and skip recommended GUI/Vulkan bloat (already downloaded `.deb` files stay cached):
  ```sh
  apt-get install -y --no-install-recommends -o Acquire::ForceIPv4=true ffmpeg fonts-dejavu-core
  ```
- If it is still slow, switch `deb.debian.org` to another regional Debian mirror (e.g. `ftp.sg.debian.org` or `ftp.de.debian.org`) in `/etc/apt/sources.list.d/debian.sources` and run `apt update`, then re-run the `curl` line above.
