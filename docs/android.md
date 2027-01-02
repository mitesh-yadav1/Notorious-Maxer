# Notorious maxer on Android (Termux + Debian 13)

You can run **Notorious maxer** on any **64-bit Android phone** using **Debian 13** inside **Termux**.

> **Important:**
> - Install **Termux from F-Droid** — do **not** use the Google Play Store version (it is outdated and breaks installs).
> - Always look at the start of your prompt so you paste commands in the right place:
>   - `~ $` = **plain Termux**
>   - `root@localhost:~#` = **inside Debian**

---

## One-time setup

Paste **one line at a time**, make sure it stayed on one line, then press Enter.

### Step 1 — Install Debian (in Termux: `~ $`)
```sh
pkg upgrade -y
pkg install -y proot-distro
proot-distro install debian
proot-distro login debian
```
Your prompt should now change from `~ $` to **`root@localhost:~#`**.

### Step 2 — Check Debian version (in Debian: `root@localhost:~#`)
```sh
cat /etc/debian_version
```
It must start with **`13`**.

> If it shows `12`, Streaming will fail because Debian 12 ships glibc `2.36` (Streaming needs `2.38+`). Exit back to Termux (`exit`), then run:
> ```sh
> pkg upgrade -y
> proot-distro remove debian
> proot-distro install debian
> proot-distro login debian
> ```

### Step 3 — Install Notorious maxer & all requirements (in Debian: `root@localhost:~#`)
```sh
apt update
apt install -y curl python3-venv
curl -fsSL https://raw.githubusercontent.com/mitesh-yadav1/Notorious-Maxer/main/install.sh | sh
```
Wait for it to finish. It automatically:
- Downloads Notorious maxer to `/root/notorious-maxer`
- Creates `.venv` and installs Python packages (`websockets`, `davey`, `truststore`)
- Installs Node.js `24.x`, `ffmpeg` (with `libx264`, using `--no-install-recommends` to skip GUI bloat), `fonts-dejavu-core` (for the stream card), and `Streamer` npm packages
- Creates the `nmx` shortcut at `/usr/local/bin/nmx`
- Skips anything that is already installed

> **Don't need Streaming?** If you only want **Game Time -> Endpoint run** (and Game Variety / Inspect Profile) without downloading Node.js or `ffmpeg`, use this line instead:
> ```sh
> curl -fsSL https://raw.githubusercontent.com/mitesh-yadav1/Notorious-Maxer/main/install.sh | NOTORIOUS_SKIP_STREAM_DEPS=1 sh
> ```
> **What does "Endpoint run" mean?** Game Time has three modes: *Stand-ins* (starts fake game processes next to the Discord desktop app — PC only), *Mobile Stand-ins* (runs 1x real-time Game Time heartbeats with Node.js 22+, wake lock, and zero extra npm deps — works great on Android), and *Endpoint run* (sends batched game-activity telemetry directly to Discord over HTTPS — works on Android too without Node.js).

### Step 4 — Optional: let `nmx` work straight from plain Termux (`~ $`)
Run this **only after Step 3 finishes** inside Debian. Type `exit` to return to plain Termux (`~ $`), then run:
```sh
printf '#!/bin/sh\nexec proot-distro login debian -- /usr/local/bin/nmx "$@"\n' > "$PREFIX/bin/nmx"
chmod +x "$PREFIX/bin/nmx"
```
Now you can just type `nmx` as soon as you open Termux without typing `proot-distro login debian` first.

---

## How to start it later

### Open the main menu (Game Time, Game Variety, Inspect, etc.)
- **If you did Step 4 (from plain Termux `~ $`):**
  ```sh
  nmx
  ```
- **Without Step 4 (log into Debian first):**
  ```sh
  proot-distro login debian
  nmx
  ```
- **Direct command (without the `nmx` shortcut, inside Debian):**
  ```sh
  cd ~/notorious-maxer
  .venv/bin/python NotoriousMaxer.py
  ```

### Start Streaming
You can start it directly from the menu:
1. Run `nmx` -> **Streaming** -> **Start streaming**.
2. Pick your mode and voice channel.
3. When asked, select **Yes, run here in this terminal** — your account token is handed off automatically with no command copy-paste needed.

Or start the streamer directly without the menu (inside Debian `root@localhost:~#`):
```sh
cd ~/notorious-maxer/Streamer
node Streamer.js
```
1. Paste your account token when asked once (saved to `Streamer/streamertoken2.json`).
2. Pick a streaming mode with ↑ ↓ and press Enter.
3. Pick a voice channel from your server list (your own private server + an alt running **Start Watcher** avoids crowded-channel stream drops).

> **Keep the menu open at the same time:** swipe in from the left edge of Termux -> **New session**, then run `proot-distro login debian` -> `nmx` so the stream keeps running in the first session.

### Keep it running in the background
- Pull down your Android notification shade -> find **Termux** -> tap **Acquire wakelock** so Android doesn't pause or kill it when the screen turns off.
- To stop a stream cleanly, type `end` and press Enter (or press `Ctrl+C`).

---

## How to update

Stop any running stream with `end`, then inside Debian (`root@localhost:~#`) run:
```sh
curl -fsSL https://raw.githubusercontent.com/mitesh-yadav1/Notorious-Maxer/main/install.sh | sh
```
Your saved logins (`session.json`, `accounts/`, `Watcher/watcher_session.json`, `Streamer/streamertoken2.json`), custom video (`Streamer/assets/`), and streamed hours (`Streamer/streamer_stats.json`) stay untouched.

---

## Quick fixes (troubleshooting)

### 1. `Error: Unable to locate package python3-venv`
You pasted the Debian `apt` commands in **plain Termux** (`~ $`). Run `proot-distro login debian` first so your prompt says `root@localhost:~#`, then run Step 3 again.

### 2. `apt` downloads crawl at `15–70 kB/s` even on fast Wi-Fi/data
Press `Ctrl+C` (already downloaded files stay cached), then inside Debian (`root@localhost:~#`) force IPv4 and skip recommended packages:
```sh
apt-get install -y --no-install-recommends -o Acquire::ForceIPv4=true ffmpeg fonts-dejavu-core
```
If `deb.debian.org` is still slow, switch to a regional mirror in Debian 13's sources file and retry:
```sh
sed -i 's|deb.debian.org|ftp.sg.debian.org|g' /etc/apt/sources.list.d/debian.sources
apt update
apt-get install -y --no-install-recommends -o Acquire::ForceIPv4=true ffmpeg fonts-dejavu-core
```
Then re-run the `curl ... | sh` line from Step 3 to finish setup (it skips everything already installed).

### 3. `nmx: command not found`
- If your prompt is **`~ $`** (plain Termux): either run `proot-distro login debian` first, or add the Termux wrapper from Step 4.
- If your prompt is **`root@localhost:~#`** (inside Debian): create `/usr/local/bin/nmx` directly:
  ```sh
  printf '#!/bin/sh\ncd /root/notorious-maxer || exit 1\nexec /root/notorious-maxer/.venv/bin/python NotoriousMaxer.py "$@"\n' > /usr/local/bin/nmx
  chmod +x /usr/local/bin/nmx
  hash -r
  nmx
  ```

### 4. `Warning: proot-distro should not be executed as root user` when running `nmx`
This means you ran Step 4's Termux wrapper while `/usr/local/bin/nmx` didn't exist inside Debian yet. Run the 4 lines from **Fix #3** inside Debian (`root@localhost:~#`) to create `/usr/local/bin/nmx`, and it will stop happening.

### 5. `nmx` still says `.venv/bin/python: not found`
Re-run the installer inside Debian (`root@localhost:~#`):
```sh
curl -fsSL https://raw.githubusercontent.com/mitesh-yadav1/Notorious-Maxer/main/install.sh | sh
```
