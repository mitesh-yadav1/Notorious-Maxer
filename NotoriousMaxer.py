#!/usr/bin/env python3
# NotoriousMaxer.py
from __future__ import annotations

import atexit
import base64
import codecs
import importlib
import importlib.util
import json
import math
import os
import platform
import random
import re
import select
import shlex
import shutil
import signal
import subprocess
import sys
import sysconfig
import tempfile
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path
from types import SimpleNamespace
from typing import Any, Iterator, Sequence

try:
    import truststore
    truststore.inject_into_ssl()
except Exception:
    pass

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "lib"))
try:
    import secret_store
except ImportError:
    sys.exit("lib/secret_store.py is missing next to NotoriousMaxer.py.")

try:
    import auto_install
except ImportError:
    auto_install = None

SECRET_FIELDS = ("token", "cookie", "analytics_token", "fingerprint")

SYSTEM_PYTHON_POSIX = os.name != "nt" and sys.prefix == sys.base_prefix
STARTUP_PATH = os.environ.get("PATH", "")


def _install_package(name: str) -> bool:
    try:
        result = run_with_loader(
            name,
            [sys.executable, "-m", "pip", "install", "--quiet", "--disable-pip-version-check", name],
            timeout=300,
        )
    except Exception:
        return False
    return result.returncode == 0


WORKSPACE_DIR = Path(__file__).resolve().parent
STATE_STORAGE_PATH = WORKSPACE_DIR / "session.json"
PRIMARY_STATE_PATH = STATE_STORAGE_PATH
ACCOUNTS_DIR = WORKSPACE_DIR / "accounts"
LAST_ACCOUNT_FILE = ACCOUNTS_DIR / ".last"
WATCHER_DIR = WORKSPACE_DIR / "Watcher"
WATCHER_SCRIPT = WATCHER_DIR / "stream_watcher.py"
WATCHER_FILES = ("stream_watcher.py", "watcher_voice.py", "watcher_common.py")
WATCHER_PACKAGES = ("websockets", "davey")
DAVEY_PROBE = "import davey, sys; sys.exit(not hasattr(davey.DaveSession, 'prepare_transition'))"
STREAMER_DIR = WORKSPACE_DIR / "Streamer"
STREAMER_SCRIPT = STREAMER_DIR / "Streamer.js"
STREAMER_STATS = STREAMER_DIR / "streamer_stats.json"
STREAMER_HANDOFF = STREAMER_DIR / "streamertoken_handoff.json"
STREAMER_HANDOFF_TTL = 120.0
STREAMER_PINS = {"@lng2004/discord.js-selfbot-v13": "3.7.2", "@dank074/discord-video-stream": "7.0.0"}
STREAMER_PACKAGES = tuple(STREAMER_PINS)
STREAMER_NODE_MIN = (22, 18)
STREAMER_GLIBC_MIN = (2, 38)
GAMETIME_DIR = WORKSPACE_DIR / "GameTime"
GAMETIME_SCRIPT = GAMETIME_DIR / "GameTime.py"
APP_VERSION = "1.4.4"
DATABASE_STORAGE_PATH = WORKSPACE_DIR / "data" / "games.json"

REST_IDENTITY_URL = "https://discord.com/api/v9/users/@me?with_analytics_token=true"
DISCORD_USERS_API = "https://discord.com/api/v9/users"
DISCORD_GUILDS_API = "https://discord.com/api/v9/guilds"
TELEMETRY_INGEST_URL = "https://discord.com/api/v9/science"
DISCORD_CATALOG_URL = "https://cdn.discordapp.com/detectables/games.json"

DISPATCH_BATCH_LIMIT = 50
GAME_TIME_MENU = "Game Time"
MAX_GAME_HOURS = 24.0
VARIETY_DEFAULT_HOURS = 1.0
NETWORK_COOLDOWN_SEC = 0.3
TOKEN_EXPIRY_THRESHOLD_SEC = 12 * 3600
TOKEN_SNIPPET = (
    "copy(((w=webpackChunkdiscord_app).push([[Symbol()],{},o=>{try{Object.values(o.c)"
    ".some(e=>e.exports?.setToken&&(w.t=e.exports.getToken()))}catch{}}]),w.t))"
)
COOKIE_HELP = (
    "How to get your cookie (it is in the @me request in the Network tab):",
    "1. Open https://discord.com/app in your browser and log in.",
    "2. Press F12 (Ctrl+Shift+I, Cmd+Option+I on a Mac) and open the Network tab.",
    "3. Type @me in the filter box, then reload the page (F5) so the request shows up.",
    "4. Click the @me request (discord.com/api/v9/users/@me).",
    "5. Headers > Request Headers > find cookie and copy its whole value.",
    "   Or: right-click the @me request > Copy > Copy as cURL (bash) and paste that, the cookie is picked out for you.",
    "Not in the list? Cloudflare only sets it after a challenge. Try a private window or a fresh network.",
    "It is tied to your IP and this script's User-Agent, and it expires. Use 'Refresh Credentials & Cookie' in the menu to update it.",
)
TOKEN_HELP = (
    "Or get your token from the Network tab:",
    "1. Open https://discord.com/app in your browser and log in.",
    "2. Press F12 (Ctrl+Shift+I, Cmd+Option+I on a Mac) and open the Network tab.",
    "3. Type /api in the filter box, then click around Discord (switch a channel) to trigger requests.",
    "4. Click any request to discord.com/api (for example library, science or messages).",
    "5. Headers > Request Headers > find authorization and copy its value.",
    "Never share your token. Anyone with it has full access to the account.",
)
BACK_TO_MENU = -1.0
CREDENTIALS_MENU = "Refresh Credentials & Cookie"
LEVEL_BADGE_IDS = (20, 21, 19, 18)
STREAMING_BADGE_ID = 19
ESC_SEQ_TIMEOUT = 0.5

DESKTOP_CLIENT_VERSION = "1.0.9253"
DESKTOP_BUILD_IDENTIFIER = 594031
PLATFORM_BUILD_IDENTIFIER = 88414
PLATFORM_OS_REVISION = "10.0.26200"
CLIENT_LOCALE = "en-US"
CLIENT_TIMEZONE = "UTC"
USER_AGENT_IDENTIFIER = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) discord/1.0.9253 Chrome/148.0.7778.280 "
    "Electron/42.7.1 Safari/537.36"
)

_POWERSHELL_PE_ANALYZER = r'''
param(
  [int]$ProcessId = 0,
  [string]$Path,
  [Parameter(Mandatory = $true)][string]$UserId
)

Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;

public static class CertPubKeyHash {
  const uint X509_ASN_ENCODING = 0x00000001;
  const uint PKCS_7_ASN_ENCODING = 0x00010000;
  const uint CALG_SHA_256 = 0x0000800C;

  [StructLayout(LayoutKind.Sequential)] struct Blob { public uint cbData; public IntPtr pbData; }
  [StructLayout(LayoutKind.Sequential)] struct AlgId { public IntPtr pszObjId; public Blob Parameters; }
  [StructLayout(LayoutKind.Sequential)] struct BitBlob { public uint cbData; public IntPtr pbData; public uint cUnusedBits; }
  [StructLayout(LayoutKind.Sequential)] struct PubKeyInfo { public AlgId Algorithm; public BitBlob PublicKey; }
  [StructLayout(LayoutKind.Sequential)] struct FileTime { public uint Low; public uint High; }
  [StructLayout(LayoutKind.Sequential)]
  struct CertInfo {
    public uint Version; public Blob SerialNumber; public AlgId SignatureAlgorithm; public Blob Issuer;
    public FileTime NotBefore; public FileTime NotAfter; public Blob Subject;
    public PubKeyInfo SubjectPublicKeyInfo; public BitBlob IssuerUniqueId; public BitBlob SubjectUniqueId;
    public uint ExtensionCount; public IntPtr Extensions;
  }
  [StructLayout(LayoutKind.Sequential)]
  struct CertContext {
    public uint EncodingType; public IntPtr Encoded; public uint EncodedSize;
    public IntPtr CertInfo; public IntPtr Store;
  }

  [DllImport("crypt32.dll", SetLastError = true)]
  static extern bool CryptHashPublicKeyInfo(
    IntPtr provider, uint algid, uint flags, uint encoding, ref PubKeyInfo info, byte[] hash, ref uint hashSize);

  public static byte[] Hash(IntPtr certContext) {
    var ctx = Marshal.PtrToStructure<CertContext>(certContext);
    var info = Marshal.PtrToStructure<CertInfo>(ctx.CertInfo);
    var hash = new byte[32];
    uint hashSize = 32;
    if (!CryptHashPublicKeyInfo(IntPtr.Zero, CALG_SHA_256, 0, X509_ASN_ENCODING | PKCS_7_ASN_ENCODING, ref info.SubjectPublicKeyInfo, hash, ref hashSize) || hashSize != 32)
      throw new InvalidOperationException("CryptHashPublicKeyInfo failed");
    return hash;
  }
}
"@

if (!$Path) {
  if (!$ProcessId) { throw "Pass -Path <exe> or -ProcessId <pid>." }
  $Path = (Get-Process -Id $ProcessId).Path
}
if (!$Path) { throw "Could not resolve executable path." }

$fs = [IO.File]::Open($Path, [IO.FileMode]::Open, [IO.FileAccess]::Read, [IO.FileShare]::ReadWrite -bor [IO.FileShare]::Delete)
try {
  $fileSize = [UInt64]$fs.Length
  $readSize = [int][Math]::Min($fs.Length, 0x10000)
  $buf = [byte[]]::new($readSize)
  $read = $fs.Read($buf, 0, $readSize)
  if ($read -lt 0x40) { throw "File prefix is too small." }
  if ($read -ne $readSize) { [Array]::Resize([ref]$buf, $read) }
} finally {
  $fs.Dispose()
}

if ([BitConverter]::ToUInt16($buf, 0) -ne 0x5A4D) { throw "Not an MZ executable." }
$pe = [BitConverter]::ToInt32($buf, 0x3C)
if ($pe -lt 0 -or [BitConverter]::ToUInt32($buf, $pe) -ne 0x4550) { throw "Not a PE executable." }

$fh = $pe + 4
$sections = [BitConverter]::ToUInt16($buf, $fh + 2)
$timestamp = [BitConverter]::ToUInt32($buf, $fh + 4)
$optSize = [BitConverter]::ToUInt16($buf, $fh + 16)
$opt = $fh + 20
$isPe32Plus = [BitConverter]::ToUInt16($buf, $opt) -eq 0x20B
if (!$isPe32Plus) { throw "Discord only fingerprints PE32+." }
$sizeOfImage = [BitConverter]::ToUInt32($buf, $opt + 56)

$sectionTable = $opt + $optSize
$sha256 = [Security.Cryptography.SHA256]::Create()
$headerHash = $sha256.ComputeHash([byte[]]$buf[0..($sectionTable - 1)])
$sectionHash = $sha256.ComputeHash([byte[]]$buf[$sectionTable..($sectionTable + $sections * 40 - 1)])

$machineGuid = (Get-ItemProperty -Path "HKLM:\SOFTWARE\Microsoft\Cryptography" -Name MachineGuid).MachineGuid
$machineUserHash = $sha256.ComputeHash([Text.Encoding]::UTF8.GetBytes($machineGuid + $UserId))

$sig = Get-AuthenticodeSignature -LiteralPath $Path
$signed = $sig.Status -eq "Valid" -and $sig.SignerCertificate
if ($signed) {
  $name = $sig.SignerCertificate.GetNameInfo([Security.Cryptography.X509Certificates.X509NameType]::SimpleName, $false)
  $certHash = $sha256.ComputeHash([Text.Encoding]::UTF8.GetBytes($name) + [CertPubKeyHash]::Hash($sig.SignerCertificate.Handle))
} else {
  $certHash = [byte[]]::new(32)
}

$flags = 0
if ($signed) { $flags += 1 }
if ($isPe32Plus) { $flags += 2 }

$out = [byte[]](@(1, [byte]$flags) +
  [BitConverter]::GetBytes($fileSize) +
  [BitConverter]::GetBytes($timestamp) +
  [BitConverter]::GetBytes($sizeOfImage) +
  $headerHash + $machineUserHash + $sectionHash + $certHash)

$key = $sha256.ComputeHash([Text.Encoding]::UTF8.GetBytes($UserId + "https://discord.com/careers"))
for ($i = 1; $i -lt $out.Length; $i++) {
  $out[$i] = $out[$i] -bxor $key[($i - 1) -band 31]
}

[Convert]::ToBase64String($out)
'''


def extract_account_snowflake(auth_token: str) -> str:
    try:
        prefix = auth_token.split(".", 1)[0]
        padding = "=" * (-len(prefix) % 4)
        return base64.b64decode(prefix + padding).decode("utf-8")
    except Exception:
        return ""


_TOKEN_SHAPE = re.compile(r"[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{4,}\.[A-Za-z0-9_-]{20,}")
_PASTE_NOISE = re.compile(r"\x1b\[20[01]~|[​-‍⁠﻿]")


def clean_token(raw: str) -> tuple[str, str]:
    val = _PASTE_NOISE.sub("", raw).strip().strip("\"'`").strip()
    val = re.sub(r"(?i)^(authorization\s*:\s*|bearer\s+)", "", val).strip().strip("\"'`")
    if "webpackChunk" in val or val.startswith("copy("):
        return "", ("That is the console snippet, not the token. Run it in the Discord console first "
                    "(a browser may ask you to type 'allow pasting'), then paste the token it copied.")
    if not _TOKEN_SHAPE.fullmatch(val) or not extract_account_snowflake(val).isdigit():
        return "", "That does not look like a Discord token (three parts separated by dots, no spaces)."
    return val, ""


def build_binary_signature(account_id: str, file_path: str = "", active_pid: int = 0) -> str:
    if os.name != "nt":
        raise RuntimeError("Fingerprint generation requires a Windows runtime.")
    temp_script = Path(tempfile.gettempdir()) / f"sig_gen_{uuid.uuid4().hex}.ps1"
    temp_script.write_text(_POWERSHELL_PE_ANALYZER, encoding="utf-8")
    try:
        cmd = [
            "powershell", "-NoProfile", "-ExecutionPolicy", "Bypass",
            "-File", str(temp_script), "-UserId", account_id
        ]
        cmd += (["-ProcessId", str(active_pid)] if active_pid else ["-Path", file_path])
        execution = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    finally:
        try:
            temp_script.unlink()
        except OSError:
            pass
    if execution.returncode != 0:
        err_msg = (execution.stderr or execution.stdout or "").strip().splitlines()
        raise RuntimeError(err_msg[-1] if err_msg else "PowerShell fingerprint generation failed.")
    lines = [line.strip() for line in execution.stdout.splitlines() if line.strip()]
    if not lines:
        raise RuntimeError("Fingerprint generator yielded empty output.")
    return lines[-1]


BANNER_ART = r"""
  ███▒  ██▒  ██████▒  ████████▒  ██████▒  ███████▒  ██████▒  ██████▒  ██▒   ██▒  ███████▒
  ████▒ ██▒ ██▒▒▒▒██▒  ▒▒██▒▒▒▒ ██▒▒▒▒██▒ ██▒▒▒▒██▒  ▒██▒▒▒ ██▒▒▒▒██▒ ██▒   ██▒ ██▒▒▒▒▒▒▒
  ██▒██▒██▒ ██▒   ██▒    ██▒    ██▒   ██▒ ███████▒▒   ██▒   ██▒   ██▒ ██▒   ██▒  ██████▒
  ██▒ ████▒ ██▒   ██▒    ██▒    ██▒   ██▒ ██▒▒▒██▒    ██▒   ██▒   ██▒ ██▒   ██▒   ▒▒▒▒██▒
  ██▒  ▒██▒  ██████▒▒    ██▒     ██████▒▒ ██▒   ██▒ ██████▒  ██████▒▒  ██████▒▒ ███████▒▒
   ▒▒    ▒▒   ▒▒▒▒▒▒      ▒▒      ▒▒▒▒▒▒   ▒▒    ▒▒  ▒▒▒▒▒▒   ▒▒▒▒▒▒    ▒▒▒▒▒▒   ▒▒▒▒▒▒▒

                    ███▒   ███▒  ██████▒  ██▒   ██▒ ████████▒ ███████▒
                    ████▒ ████▒ ██▒▒▒▒██▒  ██▒ ██▒▒ ██▒▒▒▒▒▒▒ ██▒▒▒▒██▒
                    ██▒████▒██▒ ████████▒   ████▒▒  ██████▒   ███████▒▒
                    ██▒ ██▒▒██▒ ██▒▒▒▒██▒  ██▒▒██▒  ██▒▒▒▒▒   ██▒▒▒██▒
                    ██▒  ▒▒ ██▒ ██▒   ██▒ ██▒▒  ██▒ ████████▒ ██▒   ██▒
                     ▒▒      ▒▒  ▒▒    ▒▒  ▒▒    ▒▒  ▒▒▒▒▒▒▒▒  ▒▒    ▒▒
"""

ANSI_RESET = "\x1b[0m"
GOLD = "\x1b[38;2;237;203;64m"
GOLD_BOLD = "\x1b[1;38;2;237;203;64m"

INSPECT_MENU = "Inspect Discord Profile & Badges"
ORB_VOID_MENU = "Void Badge"
ORB_VOID_URL = "https://discord.com/api/v9/users/@me/virtual-currency/orb-void"
ORB_VOID_SINK_ID = "1586948886608478208"
ORB_BALANCE_URL = "https://discord.com/api/v9/users/@me/virtual-currency/balance"
ORB_VOID_BADGE_ID = 23
ORB_VOID_TIERS = (
    ("Eclipse", 1), ("Meteorite", 500), ("Comet", 1_000), ("Aurora", 5_000), ("Protostar", 10_000),
    ("Supergiant", 30_000), ("Nebula", 100_000), ("Magnetar", 200_000), ("Supernova", 350_000), ("Quasar", 500_000),
)
ORB_VOID_TIER_COLORS = (
    ("809aa8",), ("5e93ac",), ("2e82a8",), ("0886dc",), ("10c0af",), ("42b534",),
    ("926ef5", "3fbe39"), ("f225fe", "4e3ffd"), ("fc378e", "2c9bac", "821fc3"), ("fd7022", "feb702", "fc08d5"),
)
ORB_VOID_ROLLOUT_NOTE = "The Void badge is only being tested on select people right now and will be released to everyone soon."
FINGERPRINT_MENU = "Configure Executable Fingerprint"
EXIT_MENU = "Exit"
SWITCH_ACCOUNT_MENU = "Switch Account"
ADD_ACCOUNT_MENU = "Add Another Account"
MENU_ITEM_COLORS = {
    SWITCH_ACCOUNT_MENU: "38;2;155;120;255",
    ADD_ACCOUNT_MENU: "38;2;92;214;130",
    INSPECT_MENU: "38;2;88;101;242",
    ORB_VOID_MENU: "38;2;186;104;255",
    CREDENTIALS_MENU: "38;2;255;159;67",
    FINGERPRINT_MENU: "38;2;46;196;182",
    EXIT_MENU: "91",
}
GOLD_DIM = "\x1b[38;2;201;164;14m"
GOLD_STOPS = ((237, 203, 64), (201, 164, 14))
SPIN_FRAMES = ("⠋", "⠙", "⠹", "⠸", "⠼", "⠴", "⠦", "⠧", "⠇", "⠏")


def badge_progress(badges: list, wanted: tuple = ()) -> list[tuple[int, str, float | None]]:
    by_id = {b.get("badge_id"): b for b in badges if isinstance(b, dict)}
    rows = []
    for badge_id in (i for i in (wanted or LEVEL_BADGE_IDS) if i in by_id):
        badge = by_id[badge_id]
        tiers = {t.get("key"): t for t in badge.get("tiers") or [] if isinstance(t, dict)}
        current = (tiers.get(badge.get("current_tier")) or {}).get("name") or "none"
        line = f"{badge.get('name')}: {badge.get('info_label') or '-'} · tier {current}"
        upcoming = tiers.get(badge.get("next_tier"))
        if upcoming:
            need = (upcoming.get("requirements") or [{}])[0]
            line += f" · next {upcoming.get('name')} at {need.get('threshold')} {need.get('unit', '')}".rstrip()
        elif badge.get("current_tier"):
            line += " · highest tier"
        if badge.get("hidden"):
            line += " · hidden on profile"
        progress = badge.get("progress") if isinstance(badge.get("progress"), list) else []
        try:
            value = float(progress[0].get("current"))
        except (IndexError, AttributeError, TypeError, ValueError):
            value = None
        rows.append((badge_id, line, value if value is not None and math.isfinite(value) else None))
    return rows


def orb_void_advice(balance: int, thrown: int) -> list[str]:
    total = balance + thrown
    current = next((n for n, c in reversed(ORB_VOID_TIERS) if thrown >= c), "none")
    lines = [f"Orbs: {balance:,} · Thrown: {thrown:,} · Level: {current}"]
    best = next(((n, c) for n, c in reversed(ORB_VOID_TIERS) if thrown < c <= total), None)
    upcoming = next(((n, c) for n, c in ORB_VOID_TIERS if c > total), None)
    advice = []
    if best:
        advice.append(f"Recommended: {best[0]} (throw {best[1] - thrown:,})")
    if upcoming:
        advice.append(f"{upcoming[0]} needs {upcoming[1] - total:,} more")
    lines.append(" · ".join(advice) or "Highest level reached")
    return lines


def orb_void_gradient(text: str, stops: tuple) -> str:
    rgb = [tuple(bytes.fromhex(stop)) for stop in stops]
    out = []
    for i, char in enumerate(text):
        pos = i / max(len(text) - 1, 1) * (len(rgb) - 1)
        low = min(int(pos), max(len(rgb) - 2, 0))
        high = min(low + 1, len(rgb) - 1)
        r, g, b = (round(x + (y - x) * (pos - low)) for x, y in zip(rgb[low], rgb[high]))
        out.append(f"\x1b[38;2;{r};{g};{b}m{char}")
    return "".join(out)


def orb_void_paint(line: str, text: str, number: str) -> str:
    colors = {name: stops for (name, _), stops in zip(ORB_VOID_TIERS, ORB_VOID_TIER_COLORS)}

    def paint(match: re.Match) -> str:
        word = match.group()
        if word in colors:
            return orb_void_gradient(word, colors[word]) + text
        return number + word + text

    pattern = "|".join(colors) + r"|Recommended:|\d+(?:,\d{3})*"
    return text + re.sub(pattern, paint, line)


def orb_void_bar(balance: int, thrown: int, width: int) -> list[str]:
    colors = {name: stops for (name, _), stops in zip(ORB_VOID_TIERS, ORB_VOID_TIER_COLORS)}
    total = balance + thrown
    current = next(((n, c) for n, c in reversed(ORB_VOID_TIERS) if thrown >= c), None)
    target = (next(((n, c) for n, c in reversed(ORB_VOID_TIERS) if thrown < c <= total), None)
              or next(((n, c) for n, c in ORB_VOID_TIERS if thrown < c), ORB_VOID_TIERS[-1]))
    start = current[0] if current else "None"
    start_stops = colors[current[0]] if current else ("808080",)
    share = min(thrown / target[1], 1.0)
    filled = max(int(width * share), 1 if thrown else 0)
    stops = (colors[current[0]] if current else colors[target[0]][:1]) + colors[target[0]]
    cells = ["\x1b" + cell for cell in orb_void_gradient("━" * width, stops).split("\x1b")[1:]]
    left = orb_void_gradient(start, start_stops)
    right = orb_void_gradient(target[0], colors[target[0]])
    return [f"{left} {''.join(cells[:i])}\x1b[90m{'─' * (width - i)} {right} \x1b[90m{int(share * 100)}%\x1b[0m"
            for i in range(filled + 1)]


def gold_at(t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    s = t * (len(GOLD_STOPS) - 1)
    i = min(int(s), len(GOLD_STOPS) - 2)
    f = s - i
    a, b = GOLD_STOPS[i], GOLD_STOPS[i + 1]
    return (int(a[0] + (b[0] - a[0]) * f), int(a[1] + (b[1] - a[1]) * f), int(a[2] + (b[2] - a[2]) * f))


def gold_fg(rgb: tuple[int, int, int]) -> str:
    return f"\x1b[38;2;{rgb[0]};{rgb[1]};{rgb[2]}m"


def gold_text(text: str) -> str:
    span = max(1, len(text) - 1)
    out: list[str] = []
    last = -1
    for c, ch in enumerate(text):
        if ch == " ":
            out.append(ch)
            continue
        q = round(c / span * 24)
        if q != last:
            out.append(gold_fg(gold_at(q / 24)))
            last = q
        out.append(ch)
    out.append(ANSI_RESET)
    return "".join(out)


class Banner:

    SUBTITLE = "Notorious maxer  ·  Game Time  ·  Game Variety  ·  Streaming  ·  Direct Local Mode"
    MIN_ROWS_FULL = 28
    MIN_ROWS_BODY = 10

    def __init__(self) -> None:
        self.art = [ln.rstrip() for ln in BANNER_ART.strip("\n").split("\n")]
        self.art_width = max(len(ln) for ln in self.art)
        self.region_top = 1
        self.reserved = 0

    def build(self, cols: int, rows: int) -> list[str]:
        if cols > self.art_width and rows >= self.MIN_ROWS_FULL:
            height = len(self.art)
            shadow_fg = gold_fg((120, 92, 16))
            lines: list[str] = []
            for r, raw in enumerate(self.art):
                line = raw.ljust(self.art_width)
                out: list[str] = []
                last = -1
                for c, ch in enumerate(line):
                    if ch == " ":
                        out.append(" ")
                        continue
                    if ch == "▒":
                        if last != -2:
                            out.append(shadow_fg)
                            last = -2
                        out.append(ch)
                        continue
                    q = round(((c / self.art_width) * 0.85 + (r / height) * 0.15) * 24)
                    if q != last:
                        out.append(gold_fg(gold_at(q / 24)))
                        last = q
                    out.append(ch)
                out.append(ANSI_RESET)
                lines.append("".join(out))
            lines.append(GOLD_DIM + "  " + self.SUBTITLE[: max(0, cols - 3)] + ANSI_RESET)
            return lines
        width = max(20, min(cols - 2, 64))
        sub_room = max(0, cols - 2 - 17)
        sub = ("  ·  " + self.SUBTITLE)[:sub_room]
        return [
            gold_text("━" * width),
            "  " + gold_text("Notorious maxer") + GOLD_DIM + sub + ANSI_RESET,
            gold_text("━" * width),
        ]

    def draw(self) -> None:
        if not sys.stdout.isatty():
            print("Notorious maxer")
            return
        cols, rows = shutil.get_terminal_size((120, 30))
        lines = self.build(cols, rows)
        top = len(lines) + 1
        self.region_top = 1
        self.reserved = 0
        out = "\x1b]0;Notorious maxer\x07\x1b[r\x1b[2J\x1b[3J\x1b[H" + "\n".join(lines) + "\n"
        if rows - top >= self.MIN_ROWS_BODY:
            out += f"\x1b[{top};{rows - 1}r\x1b[{top};1H"
            self.region_top = top
            tag = f"v{APP_VERSION}"
            if cols > len(tag) + 2:
                out += f"\x1b7\x1b[{rows};{cols - len(tag)}H\x1b[90m{tag}{ANSI_RESET}\x1b8"
                self.reserved = 1
            else:
                out += f"\x1b[{top};{rows}r\x1b[{top};1H"
        sys.stdout.write(out)
        sys.stdout.flush()

    def clear_screen(self) -> None:
        if sys.stdout.isatty():
            try:
                sys.stdout.write("\x1b[r\x1b[2J\x1b[3J\x1b[H\x1b[?25h")
                sys.stdout.flush()
            except Exception:
                pass

    def crt_shutdown(self) -> None:
        off = os.environ.get("NOTORIOUS_NO_CRT", "").strip().lower() in ("1", "true", "yes")
        cols, rows = shutil.get_terminal_size((120, 30))
        if off or not sys.stdout.isatty() or cols < 10 or rows < 4:
            self.clear_screen()
            return
        width, mid = cols - 1, rows // 2
        white, beam, gold, deep = (255, 255, 255), (255, 244, 204), GOLD_STOPS[0], (92, 74, 10)

        def mix(a: tuple, b: tuple, t: float) -> tuple:
            t = max(0.0, min(1.0, t))
            return tuple(int(x + (y - x) * t) // 4 * 4 for x, y in zip(a, b))

        def blank() -> list:
            return [[None] * width for _ in range(rows)]

        def text(grid: list, y: int, x: int, s: str, color: tuple) -> None:
            for i, ch in enumerate(s):
                if 0 <= y < rows and 0 <= x + i < width:
                    grid[y][x + i] = (ch, color)

        def show(grid: list, delay: float = 0.0) -> None:
            buf = ["\x1b[?2026h"]
            for y, line in enumerate(grid):
                buf.append(f"\x1b[{y + 1};1H{ANSI_RESET}\x1b[2K")
                last, skip = None, 0
                for cell in line:
                    if cell is None:
                        skip += 1
                        continue
                    if skip:
                        buf.append(f"\x1b[{skip}C")
                        skip = 0
                    if cell[1] != last:
                        last = cell[1]
                        buf.append(gold_fg(last))
                    buf.append(cell[0])
            buf.append(ANSI_RESET + "\x1b[?2026l")
            sys.stdout.write("".join(buf))
            sys.stdout.flush()
            time.sleep(delay)

        def banner_cells() -> list:
            lines = []
            for raw in self.build(cols, rows):
                color, cells = gold, []
                for part in re.split(r"(\x1b\]8;;.*?\x1b\\|\x1b\[[0-9;]*m)", raw):
                    if part.startswith("\x1b"):
                        rgb = re.search(r"38;2;(\d+);(\d+);(\d+)", part)
                        if rgb:
                            color = tuple(map(int, rgb.groups()))
                        continue
                    cells += [None if ch == " " else (ch, color) for ch in part]
                lines.append(cells[:width])
            return lines

        def braille(grid: list, cx: int, cy: int, dots: list, shade) -> None:
            cells: dict = {}
            for dx, dy, radius, angle in dots:
                color = shade(radius, angle)
                if color is None:
                    continue
                x, y = cx + dx, cy + dy
                px, py = x // 2, y // 4
                if 0 <= px < width and 0 <= py < rows:
                    bit = (0x01, 0x02, 0x04, 0x40)[y % 4] if x % 2 == 0 else (0x08, 0x10, 0x20, 0x80)[y % 4]
                    mask, best = cells.get((px, py), (0, color))
                    cells[(px, py)] = (mask | bit, max(best, color, key=sum))
            for (px, py), (mask, color) in cells.items():
                grid[py][px] = (chr(0x2800 + mask), color)

        def disc(radius: int, squash: float = 1.0) -> list:
            tall = int(radius * squash) + 1
            return [(x, y, math.hypot(x, y / squash), (math.atan2(y / squash, x) / math.tau + 0.25) % 1.0)
                    for y in range(-tall, tall + 1) for x in range(-radius - 1, radius + 2)]

        try:
            sys.stdout.write("\x1b[r\x1b[?25l\x1b[?7l\x1b[2J\x1b[3J")
            art = banner_cells()
            pad = max(0, (rows - len(art) - 4) // 2)
            left = max(0, (width - max(len(line) for line in art)) // 2)
            base = blank()
            for i, line in enumerate(art):
                for x, cell in enumerate(line):
                    if cell and pad + i < rows and left + x < width:
                        base[pad + i][left + x] = cell
                frame = [row[:] for row in base]
                if pad + i + 1 < rows:
                    text(frame, pad + i + 1, left, "▔" * min(len(line) or width, width - left), beam)
                show(frame, 0.025)

            bar_top = min(max(0, rows - 3), pad + len(art) + 1)
            size = max(4, min(width - 4, 80))
            start = (width - size) // 2
            fill_for, started = 1.0, time.monotonic()
            while True:
                p = min(1.0, (time.monotonic() - started) / fill_for)
                frame = [row[:] for row in base]
                title = "CLOSING PROCESSES"
                text(frame, bar_top, (width - len(title)) // 2, title, gold)
                eighths = int(p * size * 8)
                for i in range(size):
                    part = min(8, max(0, eighths - i * 8))
                    color = mix(GOLD_STOPS[1], beam, i / size) if part else deep
                    text(frame, bar_top + 1, start + i, " ▏▎▍▌▋▊▉█"[part] if part else "░", color)
                label = f"{int(p * 100):3d} %"
                text(frame, bar_top + 2, max(0, (width - len(label)) // 2), label, GOLD_STOPS[1])
                show(frame, 0.02)
                if p >= 1.0:
                    break
            time.sleep(0.2)

            for glow in (0.8, 0.4, 0.0):
                show([[c and (c[0], mix(c[1], white, glow)) for c in row] for row in frame], 0.05)

            steps = 16
            for i in range(1, steps + 1):
                t = i / steps
                half = round(mid * (1 - t ** 2.2))
                squeezed = blank()
                zoom = mid / max(half, 0.5)
                for y in range(max(0, mid - half), min(rows, mid + half + 1)):
                    first = max(0, round(mid + (y - mid - 0.5) * zoom))
                    source = frame[first:max(first + 1, round(mid + (y - mid + 0.5) * zoom))]
                    dim = 0.3 if (y + i) % 3 == 0 else 0.0
                    for x in range(width):
                        cell = next((row[x] for row in source if row[x]), None)
                        if cell:
                            squeezed[y][x] = (cell[0], mix(mix(cell[1], beam, t * t), deep, dim))
                if 0 <= mid - half < rows:
                    text(squeezed, mid - half, 0, "▀" * width, mix(deep, white, t))
                if mid + half < rows:
                    text(squeezed, mid + half, 0, "▄" * width, mix(deep, white, t))
                show(squeezed, 0.025)

            steps = 18
            for j in range(steps + 1):
                span = max(2, round(width * (1 - j / steps) ** 2.2))
                start = (width - span) // 2
                line = blank()
                for x in range(start, start + span):
                    edge = abs((x - start) / max(1, span - 1) * 2 - 1)
                    color = mix(white, gold, edge * edge)
                    line[mid][x] = ("━", color)
                    if edge < 0.8:
                        if mid > 0:
                            line[mid - 1][x] = ("▁", mix(color, (0, 0, 0), 0.5))
                        if mid + 1 < rows:
                            line[mid + 1][x] = ("▔", mix(color, (0, 0, 0), 0.5))
                show(line, 0.018)

            reach = max(8, min(rows * 2 - 2, width - 2))
            ripple = disc(reach)
            steps = 16
            for k in range(1, steps + 1):
                t = k / steps
                wave = reach * (1 - (1 - t) ** 2)
                after = blank()
                braille(after, width, mid * 4 + 2, ripple,
                        lambda r, a: mix(gold, (0, 0, 0), t) if abs(r - wave) < 1.4 * (1 - t) + 0.4 else None)
                text(after, mid, width // 2, "●" if t < 0.5 else "·", mix(white, deep, t))
                show(after, 0.035)
        except KeyboardInterrupt:
            pass
        finally:
            try:
                sys.stdout.write(ANSI_RESET + "\x1b[?2026l\x1b[?7h\x1b[2J\x1b[3J\x1b[H\x1b[?25h")
                sys.stdout.flush()
            except Exception:
                pass

    def release(self) -> None:
        if sys.stdout.isatty():
            try:
                if self.reserved:
                    sys.stdout.write(f"\x1b7\x1b[{shutil.get_terminal_size((120, 30)).lines};1H\x1b[2K\x1b8")
                sys.stdout.write("\x1b7\x1b[r\x1b8\x1b[?25h")
                sys.stdout.flush()
            except Exception:
                pass


BANNER = Banner()
atexit.register(BANNER.release)


def banner_fits() -> bool:
    cols, rows = shutil.get_terminal_size((120, 30))
    return cols > BANNER.art_width and rows >= BANNER.MIN_ROWS_FULL


def zoom_out_terminal() -> None:
    if os.name != "nt" or not sys.stdout.isatty() or os.environ.get("WT_SESSION") or banner_fits():
        return
    try:
        cols, rows = shutil.get_terminal_size((120, 30))
        os.system(f"mode con: cols={max(cols, BANNER.art_width + 2)} lines={max(rows, BANNER.MIN_ROWS_FULL + 1)}")
    except Exception:
        pass


def force_black_console() -> None:
    if os.name != "nt" or not sys.stdout.isatty() or os.environ.get("WT_SESSION"):
        return
    try:
        import ctypes
        from ctypes import wintypes

        class COORD(ctypes.Structure):
            _fields_ = [("X", ctypes.c_short), ("Y", ctypes.c_short)]

        class SMALL_RECT(ctypes.Structure):
            _fields_ = [("Left", ctypes.c_short), ("Top", ctypes.c_short),
                        ("Right", ctypes.c_short), ("Bottom", ctypes.c_short)]

        class CONSOLE_SCREEN_BUFFER_INFOEX(ctypes.Structure):
            _fields_ = [
                ("cbSize", ctypes.c_ulong),
                ("dwSize", COORD),
                ("dwCursorPosition", COORD),
                ("wAttributes", ctypes.c_ushort),
                ("srWindow", SMALL_RECT),
                ("dwMaximumWindowSize", COORD),
                ("wPopupAttributes", ctypes.c_ushort),
                ("bFullscreenSupported", ctypes.c_int),
                ("ColorTable", ctypes.c_ulong * 16),
            ]

        kernel = ctypes.windll.kernel32
        kernel.GetStdHandle.restype = wintypes.HANDLE
        handle = kernel.GetStdHandle(-11)
        info = CONSOLE_SCREEN_BUFFER_INFOEX()
        info.cbSize = ctypes.sizeof(info)
        if not kernel.GetConsoleScreenBufferInfoEx(handle, ctypes.byref(info)):
            return
        if (info.wAttributes >> 4) & 0xF == 0 and info.ColorTable[0] == 0:
            return
        info.ColorTable[0] = 0
        fg = info.wAttributes & 0x0F
        info.wAttributes = fg if fg else 0x07
        info.srWindow.Right += 1
        info.srWindow.Bottom += 1
        kernel.SetConsoleScreenBufferInfoEx(handle, ctypes.byref(info))
    except Exception:
        pass


POSIX_TERMINALS = {
    "x-terminal-emulator": ["-e"],
    "gnome-terminal": ["--"],
    "ptyxis": ["--"],
    "kgx": ["--"],
    "konsole": ["-e"],
    "xfce4-terminal": ["-x"],
    "mate-terminal": ["-x"],
    "lxterminal": ["-e"],
    "qterminal": ["-e"],
    "terminator": ["-x"],
    "kitty": [],
    "alacritty": ["-e"],
    "foot": [],
    "wezterm": ["start", "--"],
    "ghostty": ["-e"],
    "xterm": ["-e"],
}
DESKTOP_TERMINALS = {
    "KDE": ["konsole"],
    "GNOME": ["ptyxis", "kgx", "gnome-terminal"],
    "XFCE": ["xfce4-terminal"],
    "MATE": ["mate-terminal"],
    "LXQT": ["qterminal"],
    "LXDE": ["lxterminal"],
    "X-CINNAMON": ["gnome-terminal"],
}


TMUX_ONLY = ["tmux"]
MACOS_TERMINAL = ["osascript"]


def find_terminal_posix() -> list[str] | None:
    in_tmux = os.environ.get("TMUX") and shutil.which("tmux")
    if sys.platform == "darwin" and not in_tmux and not (os.environ.get("SSH_CONNECTION") or os.environ.get("SSH_TTY")) and shutil.which("osascript"):
        return MACOS_TERMINAL
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        return TMUX_ONLY if in_tmux else None
    candidates = list(POSIX_TERMINALS.items())
    for desktop in reversed(os.environ.get("XDG_CURRENT_DESKTOP", "").upper().split(":")):
        for name in reversed(DESKTOP_TERMINALS.get(desktop, [])):
            candidates.insert(0, (name, POSIX_TERMINALS[name]))
    try:
        preferred = shlex.split(os.environ.get("TERMINAL", ""))
    except ValueError:
        preferred = []
    if preferred:
        name, extra = preferred[0], preferred[1:]
        candidates.insert(0, (name, extra or POSIX_TERMINALS.get(os.path.basename(name), ["-e"])))
    for name, args in candidates:
        path = shutil.which(name)
        if path:
            return [path, *args]
    return TMUX_ONLY if in_tmux and not preferred else None


class PosixWatcherProcess:
    def __init__(self, terminal: subprocess.Popen, cmd: list[str]) -> None:
        self.terminal = terminal
        self.cmdline = "\0".join(cmd)
        self.started = time.time()

    def _watcher_pids(self) -> list[int]:
        pids = []
        try:
            entries = os.listdir("/proc")
        except OSError:
            return self._ps_pids()
        for entry in entries:
            if not entry.isdigit():
                continue
            try:
                with open(f"/proc/{entry}/cmdline", "rb") as fh:
                    if fh.read().decode("utf-8", "ignore").rstrip("\0") == self.cmdline:
                        pids.append(int(entry))
            except OSError:
                pass
        return pids

    def _ps_pids(self) -> list[int]:
        try:
            out = subprocess.run(["ps", "-A", "-ww", "-o", "pid=,command="], capture_output=True, text=True, timeout=5).stdout
        except (OSError, subprocess.SubprocessError):
            return []
        args = " " + " ".join(self.cmdline.split("\0")[1:])
        return [int(pid) for pid, _, command in (line.strip().partition(" ") for line in out.splitlines())
                if pid.isdigit() and command.rstrip().endswith(args)]

    def poll(self) -> int | None:
        if self.terminal.poll() is None or self._watcher_pids() or time.time() - self.started < 15:
            return None
        return self.terminal.poll()


def open_tab_posix(argv: list[str], cwd: str, title: str) -> tuple[subprocess.Popen, str] | None:
    env = os.environ
    if env.get("TERMINAL", "").strip() and (env.get("DISPLAY") or env.get("WAYLAND_DISPLAY")):
        return None
    if env.get("TMUX"):
        tab, where = ["tmux", "new-window", "-c", cwd, "-n", title], "tmux window"
    elif not sys.platform.startswith("linux"):
        return None
    elif env.get("KONSOLE_VERSION") or env.get("KONSOLE_DBUS_SERVICE"):
        tab, where = ["konsole", "--new-tab", "--workdir", cwd, "-e"], "Konsole tab"
    elif env.get("GNOME_TERMINAL_SCREEN") or env.get("GNOME_TERMINAL_SERVICE"):
        tab, where = ["gnome-terminal", "--tab", f"--working-directory={cwd}", "--"], "GNOME Terminal tab"
    elif env.get("PTYXIS_VERSION"):
        tab, where = ["ptyxis", "--tab", f"--working-directory={cwd}", "--"], "Ptyxis tab"
    elif env.get("WEZTERM_PANE"):
        tab, where = ["wezterm", "cli", "spawn", "--cwd", cwd, "--"], "WezTerm tab"
    elif env.get("KITTY_WINDOW_ID"):
        tab, where = ["kitty", "@", "launch", "--type=tab", f"--cwd={cwd}", f"--tab-title={title}"], "kitty tab"
    else:
        return None
    path = shutil.which(tab[0])
    if not path:
        return None
    try:
        proc = subprocess.Popen([path, *tab[1:], *argv], cwd=cwd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        code = proc.wait(timeout=3)
    except OSError:
        return None
    except subprocess.TimeoutExpired:
        return proc, "window"
    return (proc, where) if code == 0 else None


def open_terminal_posix(terminal: list[str], cmd: list[str], cwd: str, title: str,
                        extra_env: dict[str, str] | None = None) -> tuple[PosixWatcherProcess, str]:
    launch = ["env", *(f"{k}={v}" for k, v in extra_env.items()), *cmd] if extra_env else cmd
    argv = ["sh", "-c", 'cd "$0" && exec "$@"', cwd, *launch]
    tab = open_tab_posix(argv, cwd, title)
    if tab:
        return PosixWatcherProcess(tab[0], cmd), f"a new {tab[1]}"
    if terminal == TMUX_ONLY:
        raise OSError("tmux could not open a new window")
    if terminal == MACOS_TERMINAL:
        return open_terminal_macos(cmd, cwd, extra_env), "a new Terminal window"
    window = subprocess.Popen(terminal + argv, cwd=cwd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return PosixWatcherProcess(window, cmd), "a new window"


def open_terminal_macos(cmd: list[str], cwd: str, extra_env: dict[str, str] | None = None) -> PosixWatcherProcess:
    path = os.environ.get("PATH", "")
    pairs = ({"PATH": path} if path != STARTUP_PATH else {}) | (extra_env or {})
    env = "env " + "".join(f"{k}={shlex.quote(v)} " for k, v in pairs.items()) if pairs else ""
    line = f"cd {shlex.quote(cwd)} && exec {env}{shlex.join(cmd)}"
    proc = subprocess.Popen(["osascript", "-e", "on run argv", "-e", 'tell application "Terminal"', "-e", "activate",
                             "-e", "do script (item 1 of argv)", "-e", "end tell", "-e", "end run", line],
                            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
    try:
        err = proc.communicate(timeout=60)[1] or ""
    except subprocess.TimeoutExpired:
        return PosixWatcherProcess(proc, cmd)
    if proc.returncode != 0:
        if "-1743" in err:
            raise OSError("macOS did not allow it, let the app you run Notorious maxer in control Terminal under "
                          "System Settings > Privacy & Security > Automation")
        raise OSError((err.strip().splitlines() or [f"osascript exit code {proc.returncode}"])[-1])
    return PosixWatcherProcess(proc, cmd)


def copy_to_clipboard_posix(text: str) -> bool:
    commands = []
    if sys.platform == "darwin":
        commands.append(["pbcopy"])
    if os.environ.get("WAYLAND_DISPLAY"):
        commands.append(["wl-copy"])
    if os.environ.get("DISPLAY"):
        commands += [["xclip", "-selection", "clipboard"], ["xsel", "--clipboard", "--input"]]
    for cmd in commands:
        if shutil.which(cmd[0]):
            try:
                subprocess.run(cmd, input=text.encode("utf-8"), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=5)
                return True
            except Exception:
                continue
    if shutil.which("gdbus"):
        try:
            subprocess.run(["gdbus", "call", "--session", "--dest", "org.kde.klipper", "--object-path", "/klipper",
                            "--method", "org.kde.klipper.klipper.setClipboardContents", text],
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=5)
            return True
        except Exception:
            pass
    return False


def copy_to_clipboard(text: str) -> bool:
    if os.name == "nt":
        try:
            subprocess.run(["clip"], input=text.encode("utf-8"), check=True, timeout=5)
            return True
        except Exception:
            return False
    return copy_to_clipboard_posix(text)


def read_key() -> str:
    if os.name == "nt":
        import msvcrt
        ch = msvcrt.getwch()
        if ch in ("\x00", "\xe0"):
            return {"H": "up", "P": "down", "K": "left", "M": "right"}.get(msvcrt.getwch(), "")
        if ch in ("\r", "\n"):
            return "enter"
        if ch == "\x03":
            raise KeyboardInterrupt
        if ch == "\x1b":
            return "esc"
        return ch.lower()
    import termios
    import tty
    fd = sys.stdin.fileno()
    old = termios.tcgetattr(fd)
    try:
        tty.setraw(fd)
        raw = os.read(fd, 1)
        if raw and raw[0] >= 0xC0:
            need = 1 if raw[0] < 0xE0 else 2 if raw[0] < 0xF0 else 3
            while need and select.select([fd], [], [], ESC_SEQ_TIMEOUT)[0]:
                raw += os.read(fd, 1)
                need -= 1
        ch = raw.decode("utf-8", "ignore")
        if raw and not ch:
            return ""
        if ch == "\x1b":
            seq = ""
            while len(seq) < 2 and select.select([fd], [], [], ESC_SEQ_TIMEOUT)[0]:
                part = os.read(fd, 1)
                if not part:
                    break
                seq += part.decode("utf-8", "ignore")
            if not seq:
                return "esc"
            return {"[A": "up", "[B": "down", "[C": "right", "[D": "left", "OA": "up", "OB": "down"}.get(seq, "")
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)
    if not ch:
        return "esc"
    if ch in ("\r", "\n"):
        return "enter"
    if ch == "\x03":
        raise KeyboardInterrupt
    return ch.lower()


def menu_capacity() -> int:
    rows = shutil.get_terminal_size((120, 30)).lines
    return max(3, rows - BANNER.region_top - 1 - BANNER.reserved)


def arrow_menu(title: str, options: Sequence[str], start: int = 0) -> int | None:
    n = len(options)
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        print(f"  {title}")
        for i, opt in enumerate(options, 1):
            print(f"    {i}. {opt}")
        raw = input("  › ").strip()
        return int(raw) - 1 if raw.isdecimal() and 1 <= int(raw) <= n else None

    sel = start if 0 <= start < n else 0
    view = min(n, menu_capacity())
    off = max(0, min(sel - view // 2, n - view))

    def paint(first: bool) -> None:
        buf: list[str] = []
        if not first:
            buf.append(f"\x1b[{view}A")
        room = max(20, shutil.get_terminal_size((120, 30)).columns - 8)
        for i in range(off, off + view):
            raw = options[i]
            opt = raw if _cells(raw) <= room else _fit_cells(raw, room).rstrip()
            base = GOLD_BOLD if i == sel else "\x1b[37m"
            if opt.startswith("Recommended"):
                opt = "\x1b[92mRecommended" + base + opt[len("Recommended"):]
            more = ""
            if view < n:
                if i == off and off > 0:
                    more = " \x1b[90m▲"
                elif i == off + view - 1 and off + view < n:
                    more = " \x1b[90m▼"
            item_color = MENU_ITEM_COLORS.get(raw)
            if item_color and i == sel:
                buf.append(f"\r\x1b[2K   \x1b[1;{item_color}m› {opt}{more}{ANSI_RESET}\n")
            elif i == sel:
                buf.append(f"\r\x1b[2K   {GOLD_BOLD}› {opt}{more}{ANSI_RESET}\n")
            else:
                buf.append(f"\r\x1b[2K     {base}{opt}{more}{ANSI_RESET}\n")
        sys.stdout.write("".join(buf))
        sys.stdout.flush()

    sys.stdout.write("\x1b[?25l")
    sys.stdout.write(f"  {GOLD_BOLD}{title}{ANSI_RESET}  \x1b[90m↑/↓ move · enter select{ANSI_RESET}\n")
    paint(True)
    try:
        while True:
            key = read_key()
            if key in ("up", "k"):
                sel = (sel - 1) % n
            elif key in ("down", "j"):
                sel = (sel + 1) % n
            elif key == "enter":
                return sel
            elif key in ("esc", "q"):
                return None
            else:
                continue
            if sel < off:
                off = sel
            elif sel >= off + view:
                off = sel - view + 1
            paint(False)
    finally:
        sys.stdout.write(f"\x1b[{view + 1}A\r\x1b[J\x1b[?25h")
        sys.stdout.flush()


def _cells(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def _fit_cells(text: str, width: int) -> str:
    if _cells(text) > width:
        out, used = [], 0
        for ch in text:
            w = 2 if unicodedata.east_asian_width(ch) in "WF" else 1
            if used + w > width - 1:
                break
            out.append(ch)
            used += w
        text = "".join(out) + "…"
    return text + " " * max(0, width - _cells(text))


class LineLoader:

    def __init__(self) -> None:
        self.enabled = sys.stdout.isatty()
        self.frame = 0
        self.last_draw = 0.0
        self.active = False
        self.pct: float = 0.0
        self.dl_mb: float = 0.0
        self.total_mb: float = 0.0
        self.sub: str = ""
        self.force_bar: bool = False
        self.indeterminate: bool = False
        self.show_size: bool = True
        self._rows: int = 1

    @staticmethod
    def _width() -> int:
        return max(40, shutil.get_terminal_size((80, 24)).columns)

    def _bar(self, fill: int, width: int) -> str:
        if self.indeterminate:
            seg = max(4, width // 6)
            span = width - seg
            pos = self.frame % (2 * span) if span > 0 else 0
            pos = pos if pos <= span else 2 * span - pos
            return f"\x1b[90m{'░' * pos}{GOLD}{'█' * seg}\x1b[90m{'░' * (width - seg - pos)}{ANSI_RESET}"
        done = round(fill * width)
        done = max(0, min(done, width))
        filled = "█" * done
        empty = "░" * (width - done)
        return f"{GOLD}{filled}\x1b[90m{empty}{ANSI_RESET}"

    def _size_str(self, mb: float) -> str:
        if mb < 1.0:
            return f"{mb * 1024:.0f} KB"
        return f"{mb:.1f} MB"

    def update(self, name: str, tail: str, force: bool = False, prefix: str = "Fetching ") -> None:
        if not self.enabled:
            return
        now = time.time()
        if not force and now - self.last_draw < 0.06:
            return
        self.last_draw = now

        w = self._width()
        line_w = min(w, 100) - 5
        end = (tail[:-5] if tail.endswith(" done") else tail).rjust(10)
        name_w = max(8, line_w - len(prefix) - 5 - len(end))
        label = f"{prefix}{_fit_cells(name, name_w)}.... {end}"
        spin = SPIN_FRAMES[self.frame % len(SPIN_FRAMES)]
        self.frame += 1

        if not self.active:
            sys.stdout.write("\x1b[?25l")
            self.active = True

        show_bar = self.force_bar or self.pct > 0.0 or self.dl_mb > 0.0
        rows = [f"  {GOLD}{spin}{ANSI_RESET} \x1b[37m{_fit_cells(label, w - 5)}{ANSI_RESET}"]

        if show_bar:
            pct_str = "" if self.indeterminate else f"{int(self.pct * 100)}%"
            if self.total_mb > 0:
                size_str = f"{self._size_str(self.dl_mb)} / {self._size_str(self.total_mb)}"
            else:
                size_str = self._size_str(self.dl_mb)
            right_part = f"  {pct_str.rjust(4)}" + (f"  {size_str}" if self.show_size else "")
            bar_avail = max(10, w - 4 - len(right_part) - 2)
            if self.sub:
                sub = self.sub if len(self.sub) <= w - 8 else self.sub[: w - 9] + "…"
                rows.append(f"    \x1b[90m↳ {ANSI_RESET}\x1b[37m{sub}{ANSI_RESET}")
            rows.append(f"    {self._bar(self.pct, bar_avail)}{ANSI_RESET}\x1b[90m{right_part}{ANSI_RESET}")
        elif self.sub:
            sub = self.sub if len(self.sub) <= w - 8 else self.sub[: w - 9] + "…"
            rows.append(f"    \x1b[90m↳ {sub}{ANSI_RESET}")

        if self._rows > 1:
            sys.stdout.write(f"\x1b[{self._rows - 1}A")
        sys.stdout.write("\r")
        if len(rows) != self._rows:
            sys.stdout.write("\x1b[J")
        sys.stdout.write("\r\n".join("\x1b[2K" + r for r in rows))
        self._rows = len(rows)
        sys.stdout.flush()

    def clear(self) -> None:
        if not self.enabled or not self.active:
            return
        w = self._width()
        blank = "\r" + " " * (w - 1) + "\r"
        if self._rows > 1:
            sys.stdout.write(f"\r\x1b[{self._rows - 1}A\x1b[J\x1b[?25h")
            self._rows = 1
        else:
            sys.stdout.write(f"{blank}\x1b[?25h")
        sys.stdout.flush()
        self.active = False


_NPM_FETCH_RE = re.compile(r"http (?:fetch GET \d+ |cache (?:\S+@)?)(https?://\S+)", re.IGNORECASE)
_NPM_RUN_RE = re.compile(r"\binfo run (\S+@\S+) (\w+) (?!\{)")
_NPM_TGZ_VER_RE = re.compile(r"-(\d[\w.+-]*)\.tgz$")


class NpmProgress:
    def __init__(self) -> None:
        self.looked: set[str] = set()
        self.got: set[str] = set()
        self.cur = ""
        self.script = ""


def _parse_npm_progress(line: str, prog: "NpmProgress") -> None:
    run = _NPM_RUN_RE.search(line)
    if run:
        prog.script = f"{run.group(1)} {run.group(2)}"
        return
    m = _NPM_FETCH_RE.search(line)
    if not m:
        return
    path = urllib.parse.unquote(m.group(1).split("://", 1)[-1].split("/", 1)[-1])
    if "/-/" in path:
        name, rest = path.split("/-/", 1)
        v = _NPM_TGZ_VER_RE.search(rest)
        prog.got.add(path)
        prog.cur = f"{name}@{v.group(1)}" if v else name
    elif path:
        prog.looked.add(path)
        prog.cur = path


def is_musl() -> bool:
    return "musl" in (platform.libc_ver()[0] or "").lower() or Path("/etc/alpine-release").exists()


def _npm_expected_from_lock(cwd: str | None) -> int:
    try:
        lock = json.loads(Path(cwd or os.getcwd(), "package-lock.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0
    mach = platform.machine().lower()
    cpu = {"amd64": "x64", "x86_64": "x64", "aarch64": "arm64", "arm64": "arm64", "i386": "ia32", "i686": "ia32", "x86": "ia32"}.get(
        mach, "arm" if mach.startswith("arm") else mach)
    libc = None
    if sys.platform.startswith("linux"):
        libc = "musl" if is_musl() else "glibc"

    def fits(values: object, current: str | None) -> bool:
        if not values or current is None:
            return True
        values = [str(v) for v in values] if isinstance(values, list) else [str(values)]
        if "!" + current in values:
            return False
        wanted = [v for v in values if not v.startswith("!")]
        return not wanted or current in wanted

    count = 0
    for key, entry in (lock.get("packages") or {}).items():
        if not key or not isinstance(entry, dict) or entry.get("dev") or entry.get("link"):
            continue
        if Path(cwd or os.getcwd(), key, "package.json").is_file():
            continue
        if fits(entry.get("os"), sys.platform) and fits(entry.get("cpu"), cpu) and fits(entry.get("libc"), libc):
            count += 1
    return count


def _scan_modules(root: str) -> float:
    size = 0
    for dp, _dn, fn in os.walk(root):
        for f in fn:
            try:
                size += os.path.getsize(os.path.join(dp, f))
            except OSError:
                pass
    return size / 1_048_576


def run_with_loader(label: str, cmd: list[str], *, cwd: str | None = None, timeout: float | None = None,
                    prefix: str = "Installing ", parser: Any = None, watch_file: str | None = None) -> subprocess.CompletedProcess:
    loader = LineLoader()
    is_npm = bool(cmd) and os.path.basename(str(cmd[0])).lower().split(".")[0] == "npm"
    prog = NpmProgress()
    expected = _npm_expected_from_lock(cwd) if is_npm else 0
    if is_npm:
        loader.force_bar = True
        loader.indeterminate = True
        loader.sub = "resolving dependencies"
    elif parser or watch_file:
        loader.force_bar = True
        loader.indeterminate = True
        loader.show_size = False

    if is_npm:
        verbose_cmd = [str(c) for c in cmd]
        if "--loglevel" not in " ".join(verbose_cmd):
            verbose_cmd = [verbose_cmd[0]] + ["--loglevel=verbose"] + verbose_cmd[1:]
        proc = subprocess.Popen(
            verbose_cmd, cwd=cwd, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
            encoding="utf-8", errors="replace",
        )
    else:
        proc = subprocess.Popen(
            cmd, cwd=cwd, stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
            encoding="utf-8", errors="replace",
        )

    stderr_lines: list[str] = []
    stdout_lines: list[str] = []

    def _feed(raw: str) -> None:
        text = re.sub(r"\x1b\[[0-9;?]*[A-Za-z]", "", raw).strip()
        if not text or "stable CLI interface" in text:
            return
        if parser:
            try:
                parser(text, loader)
            except Exception:
                pass
        else:
            loader.sub = text

    def _drain(stream, store: list, parse: bool) -> None:
        for raw in stream:
            store.append(raw)
            if parse:
                _parse_npm_progress(raw, prog)
            elif not is_npm:
                _feed(raw)

    if is_npm:
        t_err = threading.Thread(target=_drain, args=(proc.stderr, stderr_lines, True), daemon=True)
        t_out = threading.Thread(target=_drain, args=(proc.stdout, stdout_lines, False), daemon=True)
        t_err.start()
        t_out.start()
    else:
        t_out = threading.Thread(target=_drain, args=(proc.stdout, stdout_lines, False), daemon=True)
        t_out.start()

    stop_mon = threading.Event()

    def _monitor() -> None:
        nm = os.path.join(cwd or os.getcwd(), "node_modules")
        base_mb = _scan_modules(nm)
        while not stop_mon.is_set():
            mb = _scan_modules(nm)
            loader.dl_mb = max(0.0, mb - base_mb)
            loader.total_mb = 0.0
            got, looked = len(prog.got), len(prog.looked)
            total = expected or (max(looked, got) if got else 0)
            if got and total:
                loader.indeterminate = False
                loader.pct = max(loader.pct, min(got / total, 0.99))
                step = f"running {prog.script}" if prog.script else prog.cur
                loader.sub = f"{step}  ({min(got, total)}/{total} packages)"
            elif prog.script:
                loader.indeterminate = True
                loader.sub = f"running {prog.script}"
            elif got:
                loader.indeterminate = True
                loader.sub = f"{prog.cur}  ({got} packages)"
            elif looked:
                loader.indeterminate = True
                loader.sub = f"resolving dependencies  ({looked} looked up)"
            stop_mon.wait(0.35)

    if is_npm:
        threading.Thread(target=_monitor, daemon=True).start()

    def _tail(path: str) -> None:
        decoder = codecs.getincrementaldecoder("utf-8-sig")("replace")
        pos, buf = 0, ""
        while True:
            last = stop_mon.is_set()
            try:
                with open(path, "rb") as fh:
                    fh.seek(pos)
                    chunk = fh.read()
                pos += len(chunk)
            except OSError:
                chunk = b""
            if chunk:
                parts = re.split(r"[\r\n]+", buf + decoder.decode(chunk))
                buf = parts.pop()
                for part in parts:
                    _feed(part)
            if last:
                if buf:
                    _feed(buf)
                return
            stop_mon.wait(0.15)

    tail_thread = None
    if watch_file:
        tail_thread = threading.Thread(target=_tail, args=(watch_file,), daemon=True)
        tail_thread.start()

    start = time.time()
    timed_out = False
    try:
        while True:
            loader.update(label, prefix.strip().lower(), prefix=prefix)
            try:
                proc.wait(timeout=0.08)
                break
            except subprocess.TimeoutExpired:
                if timeout is not None and time.time() - start > timeout:
                    proc.kill()
                    proc.wait()
                    timed_out = True
                    break
        stop_mon.set()
        if tail_thread:
            tail_thread.join(timeout=3)
        if is_npm and not timed_out:
            loader.indeterminate = False
            loader.sub = "done"
            loader.pct = 1.0
        elif (parser or watch_file) and not timed_out and proc.returncode == 0:
            loader.indeterminate = False
            loader.pct = 1.0
        loader.update(label, "timed out" if timed_out else "done", force=True, prefix=prefix)
    except KeyboardInterrupt:
        stop_mon.set()
        try:
            proc.kill()
        except Exception:
            pass
        raise
    finally:
        loader.clear()

    if is_npm:
        t_err.join(timeout=2)
        t_out.join(timeout=2)
    else:
        t_out.join(timeout=2)

    output = "".join(stdout_lines) + "".join(stderr_lines)
    if timed_out:
        raise subprocess.TimeoutExpired(cmd, timeout, output=output)
    return subprocess.CompletedProcess(cmd, proc.returncode, stdout=output, stderr="")


class TerminalInterface:
    COLOR_ALERT = "\x1b[91m"
    COLOR_PRIMARY = "\x1b[38;2;237;203;64m"
    COLOR_SUCCESS = "\x1b[92m"
    COLOR_NOTICE = "\x1b[93m"
    COLOR_TEXT = "\x1b[97m"
    COLOR_MUTED = "\x1b[90m"
    COLOR_RESET = "\x1b[0m"
    DIVIDER = "─" * 46

    def __init__(self) -> None:
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
        if sys.platform == "win32":
            self._activate_vt_processing()
            force_black_console()

    @staticmethod
    def _activate_vt_processing() -> None:
        import ctypes
        kernel = ctypes.windll.kernel32
        stdout_handle = kernel.GetStdHandle(-11)
        flags = ctypes.c_uint32()
        if kernel.GetConsoleMode(stdout_handle, ctypes.byref(flags)):
            kernel.SetConsoleMode(stdout_handle, flags.value | 0x0004)

    def _render_timestamp(self) -> str:
        return f"{self.COLOR_MUTED}{time.strftime('%H:%M:%S')}{self.COLOR_RESET}"

    def write_status(self, symbol: str, target: str, message: str, color: str, delay: float = 0.0) -> None:
        line = (f"  {self._render_timestamp()} {symbol} {self.COLOR_TEXT}{target}{self.COLOR_RESET} "
                f"{self.COLOR_MUTED}·{self.COLOR_RESET} {color}{message}{self.COLOR_RESET}")
        if delay and sys.stdout.isatty():
            for token in re.findall(r"\x1b\[[0-9;]*m|.", line):
                sys.stdout.write(token)
                if token[0] != "\x1b" and delay:
                    sys.stdout.flush()
                    try:
                        time.sleep(delay)
                    except KeyboardInterrupt:
                        delay = 0.0
            print()
            return
        print(line)

    def success(self, target: str, message: str) -> None:
        self.write_status(f"{self.COLOR_SUCCESS}✓{self.COLOR_RESET}", target, message, self.COLOR_SUCCESS)

    def dispatched(self, target: str, message: str) -> None:
        self.write_status(f"{self.COLOR_MUTED}·{self.COLOR_RESET} {self.COLOR_SUCCESS}posted{self.COLOR_RESET}", target, message, self.COLOR_SUCCESS)

    def warning(self, target: str, message: str, delay: float = 0.0) -> None:
        self.write_status(f"{self.COLOR_NOTICE}!{self.COLOR_RESET}", target, message, self.COLOR_NOTICE, delay)

    def failure(self, target: str, message: str) -> None:
        self.write_status(f"{self.COLOR_ALERT}✗{self.COLOR_RESET}", target, message, self.COLOR_ALERT)

    def log(self, message: str) -> None:
        print(f"  {self._render_timestamp()} {self.COLOR_MUTED}·{self.COLOR_RESET} {self.COLOR_TEXT}{message}{self.COLOR_RESET}")

    def separator(self) -> None:
        print(f"  {self.COLOR_MUTED}{self.DIVIDER}{self.COLOR_RESET}")

    def display_header(self) -> None:
        BANNER.draw()


_HELP_TOKENS = re.compile(
    r"(?P<url>https://[^\s,]+?(?=[.,]?(?:\s|$)))"
    r"|(?P<key>Ctrl\+Shift\+I|Cmd\+Option\+I|F12|cookie|Network tab|Request Headers|authorization|@me)"
)


def print_cookie_help(T: "TerminalInterface", lines: "tuple[str, ...] | None" = None) -> None:
    R, TXT, GOLD_C = T.COLOR_RESET, T.COLOR_TEXT, T.COLOR_PRIMARY
    CYAN, GREEN, YEL = "\x1b[96m", T.COLOR_SUCCESS, T.COLOR_NOTICE

    def paint(m: "re.Match[str]") -> str:
        return f"{CYAN if m.lastgroup == 'url' else GREEN}{m.group(0)}{TXT}"

    for i, line in enumerate(lines or COOKIE_HELP):
        ts = T._render_timestamp()
        if i == 0:
            print(f"  {ts} {GOLD_C}\x1b[1m{line}{R}")
        elif line.startswith(("Not in the list", "It is tied", "Never share")):
            print(f"  {ts} {YEL}{line}{R}")
        else:
            body = _HELP_TOKENS.sub(paint, line)
            if line[:2] in ("1.", "2.", "3.", "4.", "5."):
                body = f"{GOLD_C}{line[:2]}{TXT}{body[2:]}"
            print(f"  {ts} {TXT}{body}{R}")


_COOKIE_IN_PASTE = re.compile(
    r"""(?:cookie:\s*|(?:-b|--cookie)\s+\^?["'])([^'"^\r\n]+)""", re.I
)


def read_pasted_line(prompt: str) -> str:
    parts = [input(prompt)]
    while parts[-1].rstrip().endswith(("\\", "^")):
        try:
            parts.append(input())
        except EOFError:
            break
    return " ".join(p.rstrip().rstrip("\\^").strip() for p in parts)


def extract_cookie_header(raw: str) -> str:
    raw = raw.strip()
    m = _COOKIE_IN_PASTE.search(raw)
    if not m and raw.lower().startswith("curl "):
        return ""
    val = (m.group(1) if m else raw).strip()
    if len(val) > 1 and val[0] == val[-1] and val[0] in "'\"":
        val = val[1:-1].strip()
    return val


def fetch_base_cookies(url: str = "https://discord.com/app") -> str:
    req = urllib.request.Request(url, headers={"user-agent": USER_AGENT_IDENTIFIER})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.headers.get_all("Set-Cookie") or []
    except urllib.error.HTTPError as exc:
        raw = exc.headers.get_all("Set-Cookie") or []
    except Exception:
        return ""
    pairs = [c.split(";", 1)[0].strip() for c in raw]
    return "; ".join(p for p in pairs if "=" in p)


@dataclass
class AccountSessionState:
    token: str = ""
    cookie: str = ""
    fingerprint: str = ""
    analytics_token: str = ""
    fetched_at: int = 0
    used_games: list[str] = field(default_factory=list)
    total_games_claimed: int = 0
    total_hours_claimed: float = 0.0
    total_stream_hours_claimed: float = 0.0
    total_stream_sessions: int = 0
    stream_mode: int = 4
    stream_break_min: int = 60
    stream_own_hours: float = 2.0
    stream_own_break_min: int = 20
    stream_channel_id: str = ""
    stream_channel_name: str = ""
    stream_debug: bool = False

    @classmethod
    def restore(cls) -> "AccountSessionState":
        if STATE_STORAGE_PATH.exists():
            try:
                raw_data = json.loads(STATE_STORAGE_PATH.read_text(encoding="utf-8-sig"))
                if not isinstance(raw_data, dict):
                    raise ValueError("not a JSON object")
            except ValueError as exc:
                broken = STATE_STORAGE_PATH.with_name(f"{STATE_STORAGE_PATH.name}.broken-{int(time.time())}")
                try:
                    os.replace(STATE_STORAGE_PATH, broken)
                    secret_store._warn("session", f"session.json could not be read ({exc}), moved it to {broken.name} and started fresh.")
                except OSError:
                    pass
                return cls()
            except OSError:
                return cls()
            try:
                known_keys = set(cls().__dict__.keys())
                instance = cls(**{k: v for k, v in raw_data.items() if k in known_keys and k != "used_games"})
                instance.used_games = raw_data.get("used_games", [])
                for key, kind in (("total_games_claimed", int), ("total_hours_claimed", float),
                                  ("total_stream_hours_claimed", float), ("total_stream_sessions", int)):
                    value = getattr(instance, key)
                    ok = isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value >= 0
                    setattr(instance, key, kind(value) if ok else kind())
                migrate = False
                unreadable = set()
                for key in SECRET_FIELDS:
                    stored = str(getattr(instance, key) or "")
                    migrate = migrate or bool(stored and not secret_store.is_protected(stored) and secret_store.available())
                    value = secret_store.reveal(key, stored)
                    if not value and secret_store.is_protected(stored):
                        unreadable.add(key)
                    setattr(instance, key, value)
                instance._unreadable = unreadable
                if migrate:
                    try:
                        instance.persist()
                    except OSError:
                        pass
                return instance
            except Exception:
                pass
        return cls()

    def persist(self) -> None:
        existing = {}
        if STATE_STORAGE_PATH.exists():
            try:
                existing = json.loads(STATE_STORAGE_PATH.read_text(encoding="utf-8-sig"))
            except Exception:
                pass
        if not isinstance(existing, dict):
            existing = {}
        unreadable = {key for key in getattr(self, "_unreadable", set()) if not getattr(self, key)}
        kept = {key: existing[key] for key in unreadable if existing.get(key)}
        self._unreadable = unreadable
        existing.update(asdict(self))
        for key in SECRET_FIELDS:
            existing[key] = secret_store.protect(key, str(existing.get(key) or ""))
        existing.update(kept)
        tmp = STATE_STORAGE_PATH.with_name(STATE_STORAGE_PATH.name + ".tmp")
        try:
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                if os.name != "nt":
                    os.fchmod(fh.fileno(), 0o600)
                fh.write(json.dumps(existing, indent=2))
                fh.flush()
                os.fsync(fh.fileno())
            if os.name == "nt":
                secret_store.restrict_file(tmp, force=True)
            for attempt in range(5):
                try:
                    os.replace(tmp, STATE_STORAGE_PATH)
                    break
                except PermissionError:
                    if os.name != "nt" or attempt == 4:
                        raise
                    time.sleep(0.2)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    @property
    def requires_refresh(self) -> bool:
        return not self.analytics_token or (time.time() - self.fetched_at) > TOKEN_EXPIRY_THRESHOLD_SEC


def generate_fallback_properties() -> dict:
    return {
        "os": "Windows",
        "browser": "Discord Client",
        "release_channel": "stable",
        "client_version": DESKTOP_CLIENT_VERSION,
        "os_version": PLATFORM_OS_REVISION,
        "os_arch": "x64",
        "app_arch": "x64",
        "system_locale": CLIENT_LOCALE,
        "has_client_mods": False,
        "browser_user_agent": USER_AGENT_IDENTIFIER,
        "browser_version": "42.7.1",
        "os_sdk_version": "26200",
        "client_build_number": DESKTOP_BUILD_IDENTIFIER,
        "native_build_number": PLATFORM_BUILD_IDENTIFIER,
        "client_event_source": None,
        "client_app_state": "focused",
    }


def assemble_super_properties(signature_id: str, session_id: str) -> tuple[str, dict]:
    properties_payload = generate_fallback_properties()
    properties_payload["client_launch_id"] = str(uuid.uuid4())
    properties_payload["launch_signature"] = signature_id
    properties_payload["client_heartbeat_session_id"] = session_id
    serialized = json.dumps(properties_payload, separators=(",", ":")).encode("utf-8")
    return base64.b64encode(serialized).decode("ascii"), properties_payload


class TokenRejected(RuntimeError):
    pass


def request_analytics_credential(auth_token: str, super_properties_b64: str) -> str:
    network_req = urllib.request.Request(
        REST_IDENTITY_URL,
        headers={
            "authorization": auth_token,
            "user-agent": USER_AGENT_IDENTIFIER,
            "x-super-properties": super_properties_b64,
        }
    )
    try:
        with urllib.request.urlopen(network_req, timeout=15) as net_resp:
            parsed = json.loads(net_resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            raise TokenRejected("Discord rejected the account token (HTTP 401). It is incomplete or Discord reset it "
                                "(logout, password change), a fresh token is needed.") from exc
        raise RuntimeError(f"Discord refused the account check (HTTP {exc.code}), update the cookie or token in '{CREDENTIALS_MENU}'") from exc
    except OSError as exc:
        raise RuntimeError(f"Could not reach Discord ({getattr(exc, 'reason', exc)}), check the internet connection") from exc

    credential = parsed.get("analytics_token")
    if not credential:
        raise RuntimeError("Discord sent no analytics token, try again in a few minutes.")
    return credential


def synchronize_credentials(state: AccountSessionState, super_props_b64: str) -> None:
    if not state.requires_refresh:
        return
    state.analytics_token = request_analytics_credential(state.token, super_props_b64)
    state.fetched_at = int(time.time())
    state.persist()


@dataclass(frozen=True)
class RuntimeClientContext:
    heartbeat_session_id: str
    launch_signature_id: str
    encoded_properties: str

    @classmethod
    def initialize(cls) -> "RuntimeClientContext":
        hb_session = str(uuid.uuid4())
        launch_sig = str(uuid.uuid4())
        encoded, _raw = assemble_super_properties(launch_sig, hb_session)
        return cls(hb_session, launch_sig, encoded)


@dataclass(frozen=True)
class DetectableTitle:
    title_id: str
    display_name: str
    binary_name: str


WINDOWS_DEVICE_NAMES = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def is_safe_binary_name(name: object) -> bool:
    if not isinstance(name, str) or not name:
        return False
    return all(part and part not in (".", "..") and part == part.rstrip(". ")
               and part.split(".")[0].upper() not in WINDOWS_DEVICE_NAMES
               and not any(c in '<>:"\\|?*' or ord(c) < 32 for c in part) for part in name.split("/"))


def identify_windows_binary(game_record: dict) -> str:
    for target in game_record.get("executables", []):
        if target.get("os") == "win32" and is_safe_binary_name(target.get("name")):
            return target["name"]
    return "game.exe"


def fetch_remote_catalog() -> str:
    loader = LineLoader()
    decoder = codecs.getincrementaldecoder("utf-8")()
    json_dec = json.JSONDecoder()
    raw = bytearray()
    text = ""
    pos = 0
    started = False
    count = 0
    name = "games data"
    req = urllib.request.Request(DISCORD_CATALOG_URL, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            total = int(resp.headers.get("Content-Length") or 0)
            loader.update(name, "0% done" if total else "...", force=True)
            while True:
                chunk = resp.read(16384)
                if not chunk:
                    break
                raw.extend(chunk)
                text += decoder.decode(chunk)
                pct = min(99, int(len(raw) * 100 / total)) if total else None
                if not started:
                    k = text.find("[")
                    if k != -1:
                        started = True
                        pos = k + 1
                while started:
                    while pos < len(text) and text[pos] in " \t\r\n,":
                        pos += 1
                    if pos >= len(text) or text[pos] == "]":
                        break
                    try:
                        obj, pos = json_dec.raw_decode(text, pos)
                    except json.JSONDecodeError:
                        break
                    if isinstance(obj, dict) and obj.get("name"):
                        name = str(obj["name"])
                        count += 1
                        loader.update(name, f"{pct}% done" if pct is not None else f"{count} games")
                text = text[pos:]
                pos = 0
                loader.update(name, f"{pct}% done" if pct is not None else f"{count} games")
            loader.update(name, "100% done", force=True)
            if loader.enabled:
                time.sleep(0.25)
        content = bytes(raw).decode("utf-8")
    finally:
        loader.clear()
    try:
        DATABASE_STORAGE_PATH.parent.mkdir(parents=True, exist_ok=True)
        DATABASE_STORAGE_PATH.write_text(content, encoding="utf-8")
    except OSError:
        pass
    return content


def parse_catalog_entries(raw_json: str) -> list[DetectableTitle]:
    payload = json.loads(raw_json)
    catalog: list[DetectableTitle] = []
    registered_ids: set[str] = set()

    for item in payload:
        record_id = str(item.get("id", ""))
        if not record_id.isdigit() or record_id in registered_ids:
            continue
        if not any(entry.get("os") == "win32" and is_safe_binary_name(entry.get("name")) for entry in item.get("executables", [])):
            continue
        registered_ids.add(record_id)
        catalog.append(DetectableTitle(record_id, item.get("name", "Unknown Game"), identify_windows_binary(item)))

    return catalog


def load_game_catalog() -> list[DetectableTitle]:
    try:
        titles = parse_catalog_entries(DATABASE_STORAGE_PATH.read_text(encoding="utf-8"))
        if titles:
            return titles
    except (OSError, ValueError, AttributeError, TypeError):
        pass
    try:
        return parse_catalog_entries(fetch_remote_catalog())
    except Exception:
        return []


def is_native_termux() -> bool:
    return (sys.platform == "android" or bool(os.environ.get("TERMUX_VERSION"))
            or "com.termux" in os.environ.get("PREFIX", ""))


class TelemetryEventFabricator:
    def __init__(self, state: AccountSessionState, context: RuntimeClientContext) -> None:
        self.state = state
        self.context = context
        self._sequence_index = 0

    def _increment_sequence(self) -> int:
        self._sequence_index += 1
        return self._sequence_index

    def construct_launch_payload(self, title: DetectableTitle) -> dict:
        timestamp_now = int(time.time() * 1000)
        attributes = {
            "client_track_timestamp": timestamp_now,
            "client_heartbeat_session_id": self.context.heartbeat_session_id,
            "event_sequence_number": self._increment_sequence(),
            "game": title.display_name,
            "game_id": title.title_id,
            "verified": True,
            "elevated": False,
            "is_launcher": False,
            "game_platform": "desktop",
            "detection_method": "verified_game",
            "is_overlay_enabled": False,
            "is_overlay_game_enabled": True,
            "is_overlay_game_source": "OOP_DEFAULT_DATABASE",
            "fullscreen_type": "UNKNOWN",
            "hardware_display_count": 1,
            "overlay_method": "Disabled",
            "activity_status_enabled": True,
            "activity_status_shared_guilds": [],
            "current_user_status": "online",
            "game_detection_enabled": True,
            "executable_path": title.binary_name,
            "voice_channel_id": None,
            "voice_channel_type": None,
            "voice_channel_bitrate": None,
            "voice_channel_guild_id": None,
            "hidden_by_distributor": False,
            "game_metadata": None,
            "executable_fingerprint": self.state.fingerprint,
            "client_performance_cpu": None,
            "client_performance_memory": None,
            "cpu_core_count": None,
            "accessibility_features": 0,
            "rendered_locale": CLIENT_LOCALE,
            "launch_signature": self.context.launch_signature_id,
            "client_rtc_state": None,
            "client_app_state": "focused",
            "client_send_timestamp": timestamp_now,
        }
        if not self.state.fingerprint:
            attributes.pop("executable_fingerprint", None)
        return {"type": "launch_game", "properties": attributes}

    def construct_heartbeat_payload(
        self,
        title: DetectableTitle,
        duration_ms: int,
        session_token: str,
        is_initial: bool,
        is_final: bool,
        event_time_ms: int | None = None
    ) -> dict:
        tracked_time = int(time.time() * 1000) if event_time_ms is None else event_time_ms
        return {
            "type": "running_game_heartbeat",
            "properties": {
                "client_track_timestamp": tracked_time,
                "client_heartbeat_session_id": self.context.heartbeat_session_id,
                "event_sequence_number": self._increment_sequence(),
                "game_id": title.title_id,
                "game_name": title.display_name,
                "game_metadata": None,
                "game_executable": title.binary_name,
                "game_detection_enabled": True,
                "initial_heartbeat": is_initial,
                "final_heartbeat": is_final,
                "game_session_id": session_token,
                "duration_tracked_ms": duration_ms,
                "rtc_connection_id": None,
                "media_session_id": None,
                "launch_signature": self.context.launch_signature_id,
                "client_app_state": "focused",
                "client_send_timestamp": tracked_time,
            },
        }

    def assemble_complete_session(self, title: DetectableTitle, duration_ms: int) -> list[dict]:
        session_id = str(uuid.uuid4())
        current_time = int(time.time() * 1000)
        origin_time = current_time - duration_ms
        if origin_time < 0:
            origin_time = current_time

        return [
            self.construct_heartbeat_payload(title, 0, session_id, is_initial=True, is_final=False, event_time_ms=origin_time),
            self.construct_launch_payload(title),
            self.construct_heartbeat_payload(title, duration_ms, session_id, is_initial=False, is_final=True, event_time_ms=current_time),
        ]

    def post_telemetry_batch(self, events: Sequence[dict]) -> int:
        envelope = {"token": self.state.analytics_token, "events": list(events)}
        encoded_body = json.dumps(envelope).encode("utf-8")
        network_headers = {
            "accept": "*/*",
            "accept-language": CLIENT_LOCALE,
            "authorization": self.state.token,
            "content-type": "application/json",
            "cookie": self.state.cookie,
            "origin": "https://discord.com",
            "referer": "https://discord.com/channels/@me",
            "user-agent": USER_AGENT_IDENTIFIER,
            "x-debug-options": "bugReporterEnabled",
            "x-discord-locale": CLIENT_LOCALE,
            "x-discord-timezone": CLIENT_TIMEZONE,
            "x-super-properties": self.context.encoded_properties,
        }

        request_handle = urllib.request.Request(TELEMETRY_INGEST_URL, data=encoded_body, method="POST", headers=network_headers)
        for attempt in range(3):
            last = attempt == 2
            try:
                with urllib.request.urlopen(request_handle, timeout=15) as response:
                    return response.status
            except urllib.error.HTTPError as error:
                if error.code == 429 and not last:
                    try:
                        wait = float(error.headers.get("Retry-After") or json.loads(error.read() or b"{}").get("retry_after") or 5)
                    except (ValueError, AttributeError, TypeError):
                        wait = 5.0
                    time.sleep(min(max(wait, 1.0), 60.0))
                    continue
                if error.code >= 500 and not last:
                    time.sleep(2.0 * (attempt + 1))
                    continue
                return error.code
            except Exception:
                if not last:
                    time.sleep(2.0 * (attempt + 1))
                    continue
                return 0
        return 0


def segment_collection(items: Sequence[DetectableTitle], chunk_size: int) -> Iterator[Sequence[DetectableTitle]]:
    for idx in range(0, len(items), chunk_size):
        yield items[idx:idx + chunk_size]


class IngestionPipeline:
    def __init__(self, fabricator: TelemetryEventFabricator, terminal: TerminalInterface) -> None:
        self.fabricator = fabricator
        self.terminal = terminal
        self.accepted_ids: list[str] = []

    def execute_stream(self, titles: Sequence[DetectableTitle], session_builder) -> int:
        total_records = len(titles)
        processed_successfully = 0

        for batch_index, partition in enumerate(segment_collection(titles, DISPATCH_BATCH_LIMIT), start=1):
            accumulated_events = []
            for target in partition:
                accumulated_events.extend(session_builder(target))

            http_status = self.fabricator.post_telemetry_batch(accumulated_events)
            if http_status == 204:
                processed_successfully += len(partition)
                self.accepted_ids.extend(target.title_id for target in partition)
                self.terminal.dispatched(f"batch {batch_index}", f"{processed_successfully}/{total_records} titles accepted")
            elif http_status in (401, 403):
                self.terminal.failure(
                    f"batch {batch_index}",
                    f"[{http_status}] Authentication failed, update the token or cookie in '{CREDENTIALS_MENU}'"
                )
                return processed_successfully
            else:
                reason = "network error" if http_status == 0 else f"HTTP {http_status}"
                self.terminal.warning(f"batch {batch_index}", f"{reason}, batch skipped")

            time.sleep(NETWORK_COOLDOWN_SEC)

        return processed_successfully


STREAM_TIERS = [
    (1, "Newcomer", 1),
    (2, "Fledgling", 5),
    (3, "Breakout", 20),
    (4, "Standout", 75),
    (5, "Trendsetter", 150),
    (6, "Headliner", 300),
    (7, "Star", 500),
    (8, "Sensation", 1000),
    (9, "Visionary", 2000),
    (10, "Phenomenon", 5000),
]
STREAM_MODES = (
    ("Stream for a set time", "Stream for a set time, or until you stop it"),
    ("1 hour on, 15 min break, repeat", "1 hour on, 15 min break, repeat"),
    ("2 hours on, 15 min break, repeat", "2 hours on, 15 min break, repeat"),
    ("10 hours on, 30 min break, repeat", "10 hours on, 30 min break, repeat"),
    ("Own rhythm", "Own rhythm (you pick the hours and the break)"),
)
GUILD_PAGES_MAX = 25
STREAM_BREAK_MAX = 525_600
STREAM_CAP_HOURS = 10


def voice_channel_ref(raw: str) -> str:
    link = re.search(r"channels/(?:[0-9]+|@me)/([0-9]{17,21})", raw)
    if link:
        return link.group(1)
    ids = re.findall(r"[0-9]{17,21}", raw)
    return ids[-1] if ids else ""


class Console:
    RED = "\x1b[91m"
    GREEN = "\x1b[92m"
    YELLOW = "\x1b[93m"
    WHITE = "\x1b[97m"
    GREY = "\x1b[90m"
    RESET = "\x1b[0m"

    def __init__(self) -> None:
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
        if sys.platform == "win32":
            self._enable_ansi()

    @staticmethod
    def _enable_ansi() -> None:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        handle = kernel32.GetStdHandle(-11)
        mode = ctypes.c_uint32()
        if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
            kernel32.SetConsoleMode(handle, mode.value | 0x0004)

    def _stamp(self) -> str:
        return f"{self.GREY}{time.strftime('%H:%M:%S')}{self.RESET}"

    def _line(self, glyph: str, target: str, detail: str, color: str) -> None:
        print(f"  {self._stamp()} {glyph} {self.WHITE}{target}{self.RESET} {self.GREY}·{self.RESET} {color}{detail}{self.RESET}")

    def ok(self, target: str, detail: str) -> None:
        self._line(f"{self.GREEN}✓{self.RESET}", target, detail, self.GREEN)

    def warn(self, target: str, detail: str) -> None:
        self._line(f"{self.YELLOW}!{self.RESET}", target, detail, self.YELLOW)

    def err(self, target: str, detail: str) -> None:
        self._line(f"{self.RED}✗{self.RESET}", target, detail, self.RED)

    def info(self, detail: str) -> None:
        print(f"  {self._stamp()} {self.GREY}·{self.RESET} {self.WHITE}{detail}{self.RESET}")


def account_slots() -> list[Path]:
    slots = [PRIMARY_STATE_PATH] if PRIMARY_STATE_PATH.is_file() else []
    try:
        slots += sorted(ACCOUNTS_DIR.glob("*.json"))
    except OSError:
        pass
    return slots


def read_slot_token(path: Path) -> str:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return ""
    if not isinstance(data, dict):
        return ""
    try:
        return secret_store.reveal("token", str(data.get("token") or "")) or ""
    except Exception:
        return ""


def read_last_account() -> str:
    try:
        return LAST_ACCOUNT_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def write_last_account(snowflake: str) -> None:
    if not snowflake:
        return
    try:
        ACCOUNTS_DIR.mkdir(parents=True, exist_ok=True)
        LAST_ACCOUNT_FILE.write_text(snowflake, encoding="utf-8")
    except OSError:
        pass


def fetch_account_name(token: str, props_b64: str) -> tuple[str, str]:
    req = urllib.request.Request(
        f"{DISCORD_USERS_API}/@me",
        headers={"authorization": token, "user-agent": USER_AGENT_IDENTIFIER, "x-super-properties": props_b64},
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        return "", "token rejected" if exc.code == 401 else f"HTTP {exc.code}"
    except Exception:
        return "", "offline"
    name = str(data.get("username") or "")
    disc = str(data.get("discriminator") or "0")
    if name and disc not in ("0", ""):
        name += f"#{disc}"
    return name, ("" if name else "no username")


def list_accounts(props_b64: str) -> list[dict]:
    from concurrent.futures import ThreadPoolExecutor
    slots, tokens, seen = [], [], set()
    for path in account_slots():
        token = read_slot_token(path)
        sid = extract_account_snowflake(token)
        if not token or sid in seen:
            continue
        seen.add(sid)
        slots.append(path)
        tokens.append(token)
    if not slots:
        return []
    with ThreadPoolExecutor(max_workers=min(8, len(slots))) as pool:
        names = list(pool.map(lambda t: fetch_account_name(t, props_b64), tokens))
    out = [{"path": path, "id": extract_account_snowflake(token), "name": name, "problem": problem}
           for path, token, (name, problem) in zip(slots, tokens, names)]
    out.sort(key=lambda a: (not a["name"], a["name"].lower()))
    return out


def account_title(acc: dict) -> str:
    return acc["name"] or (f"ID {acc['id']}" if acc["id"] else "unknown account")


class ApplicationController:
    def __init__(self) -> None:
        self.terminal = TerminalInterface()
        self.stream_console = Console()
        self.state = AccountSessionState.restore()
        self.runtime_context: RuntimeClientContext | None = None
        self.fabricator: TelemetryEventFabricator | None = None
        self.catalog: list[DetectableTitle] = []
        self.game_time: Any = None
        self.streamers: dict[str, Any] = {}
        self.account_name = ""

    def start(self) -> None:
        zoom_out_terminal()
        self.terminal.display_header()
        for message in secret_store._warned.values():
            self.terminal.warning("startup", message)
        time.sleep(0.2)

        self._choose_account_at_startup()

        if not self._prepare_account():
            self._pause("exit")
            return

        self.terminal.log("loading detectable games catalog...")
        self.catalog = load_game_catalog()
        if not self.catalog:
            self.terminal.failure("catalog", "Could not load the games list from Discord. Check the internet connection and start Notorious maxer again.")
            self._pause("exit")
            return
        self.terminal.success("catalog", f"{len(self.catalog)} verified titles loaded")

        self._connect_account()

        time.sleep(0.3)
        self.render_main_menu()

    def _prepare_account(self, startup: bool = True) -> bool:
        T = self.terminal
        if not self.state.token:
            self._prompt_account_token()
        else:
            T.success("auth", "User token loaded from state")

        if not self.state.token:
            T.failure("token", "Account token is required, start Notorious maxer again and paste your token." if startup
                      else "That account has no token saved, add it again with its token.")
            return False

        if not self.state.cookie:
            self._choose_cookie()
        else:
            T.success("auth", "Clearance cookie loaded from state")

        if not self.state.cookie:
            T.failure("cookie", "A cookie is required, run Notorious maxer again and pick Auto fetch cookies or Paste your cookie." if startup
                      else "A cookie is required for that account, switch again and pick Auto fetch cookies or Paste your cookie.")
            return False
        return True

    def _connect_account(self) -> None:
        T = self.terminal
        if not self.state.fingerprint and os.name == "nt":
            T.warning("fingerprint", "Executable fingerprint not set (optional for hours, recommended for variety).")

        T.log("synchronizing analytics credentials...")
        self._renew_session()
        try:
            self._synchronize_or_ask_token()
        except Exception as exc:
            T.failure("auth", str(exc))
            T.warning("auth", f"Opening the menu anyway, use '{CREDENTIALS_MENU}' to fix your token or cookie.")
            self._pause("continue")
        else:
            T.success("auth", "Ingestion pipeline initialized")
        self._refresh_account_name()

    def _account_props(self) -> str:
        if self.runtime_context is None:
            self.runtime_context = RuntimeClientContext.initialize()
        return self.runtime_context.encoded_properties

    def _refresh_account_name(self) -> None:
        sid = extract_account_snowflake(self.state.token)
        name = fetch_account_name(self.state.token, self._account_props())[0] if self.state.token else ""
        self.account_name = name or (f"ID {sid}" if sid else "")

    def _remember_account(self) -> None:
        write_last_account(extract_account_snowflake(self.state.token))

    def _activate_slot(self, path: Path) -> None:
        global STATE_STORAGE_PATH
        STATE_STORAGE_PATH = path
        self.state = AccountSessionState.restore()
        self.game_time = None

    def _write_slot(self, path: Path, token: str) -> None:
        global STATE_STORAGE_PATH
        keep = STATE_STORAGE_PATH
        STATE_STORAGE_PATH = path
        try:
            acc = AccountSessionState.restore()
            if token != acc.token:
                acc.fetched_at = 0
                acc.analytics_token = ""
            acc.token = token
            if not acc.cookie:
                acc.cookie = self.state.cookie
            acc.persist()
        finally:
            STATE_STORAGE_PATH = keep

    def _account_menu(self, title: str, accounts: list[dict], start: int = 0, mark_current: bool = True) -> int | None:
        here = extract_account_snowflake(self.state.token) if mark_current else ""
        rows = []
        for acc in accounts:
            tag = "current" if here and acc["id"] == here else acc["problem"]
            rows.append(account_title(acc) + (f"  ·  {tag}" if tag else ""))
        return arrow_menu(title, rows, start=start)

    def _choose_account_at_startup(self) -> None:
        T = self.terminal
        if not account_slots():
            return
        T.log("checking your accounts...")
        accounts = list_accounts(self._account_props())
        if not accounts:
            return
        here = next((i for i, a in enumerate(accounts) if a["path"] == STATE_STORAGE_PATH), -1)
        if len(accounts) == 1:
            if here < 0:
                self._activate_slot(accounts[0]["path"])
            return
        last = read_last_account()
        start = next((i for i, a in enumerate(accounts) if a["id"] == last), max(here, 0))
        print()
        pick = self._account_menu("Who is logging in today?", accounts, start=start, mark_current=False)
        print()
        acc = accounts[start if pick is None else pick]
        if acc["path"] != STATE_STORAGE_PATH:
            self._activate_slot(acc["path"])
        T.success("account", f"Using {account_title(acc)}")
        self._remember_account()

    def _swap_to(self, path: Path) -> bool:
        T = self.terminal
        back = STATE_STORAGE_PATH
        self._activate_slot(path)
        if not self._prepare_account(startup=False):
            T.warning("account", "Could not log in to that account, going back to the previous one.")
            self._activate_slot(back)
            self._connect_account()
            return False
        self._connect_account()
        self._remember_account()
        return True

    def switch_account(self) -> None:
        T = self.terminal
        T.display_header()
        T.log(f"{T.COLOR_PRIMARY}{SWITCH_ACCOUNT_MENU}{T.COLOR_RESET}")
        T.log("checking your accounts...")
        accounts = list_accounts(self._account_props())
        if len(accounts) < 2:
            T.warning("account", f"Only one account is saved, use '{ADD_ACCOUNT_MENU}' to add another.")
            self._pause()
            return
        here = extract_account_snowflake(self.state.token)
        start = next((i for i, a in enumerate(accounts) if a["id"] == here), 0)
        print()
        pick = self._account_menu("Switch to", accounts, start=start)
        print()
        if pick is None or accounts[pick]["id"] == here:
            return
        if self._swap_to(accounts[pick]["path"]):
            T.success("account", f"Switched to {account_title(accounts[pick])}")
            time.sleep(1)
        else:
            self._pause()

    def add_account(self) -> None:
        T = self.terminal
        T.display_header()
        T.log(f"{T.COLOR_PRIMARY}{ADD_ACCOUNT_MENU}{T.COLOR_RESET}")
        T.log(f"Log in with another Discord account. Pick it at startup, or with '{SWITCH_ACCOUNT_MENU}'.")
        token = self._ask_token_value()
        if not token:
            T.failure("token", "No token entered, nothing was added.")
            self._pause()
            return
        sid = extract_account_snowflake(token)
        if sid == extract_account_snowflake(self.state.token):
            T.warning("account", f"That is the account you are on, use '{CREDENTIALS_MENU}' to change its token.")
            self._pause()
            return
        T.log("checking the token...")
        name, problem = fetch_account_name(token, self._account_props())
        if problem == "token rejected":
            T.failure("token", "Discord rejected that token, nothing was added.")
            self._pause()
            return
        if problem:
            T.warning("token", f"Could not verify the token ({problem}), saving it anyway.")
        existing = next((p for p in account_slots() if extract_account_snowflake(read_slot_token(p)) == sid), None)
        target = existing or ACCOUNTS_DIR / f"{sid}.json"
        try:
            ACCOUNTS_DIR.mkdir(parents=True, exist_ok=True)
            self._write_slot(target, token)
        except OSError as exc:
            T.failure("account", f"Could not save the account ({exc}).")
            self._pause()
            return
        title = name or f"ID {sid}"
        T.success("account", f"{'Updated the token for' if existing else 'Added'} {title}")
        print()
        if arrow_menu("Use it now?", [f"Switch to {title}", "Stay on the current account"]) != 0:
            return
        print()
        if self._swap_to(target):
            T.success("account", f"Switched to {title}")
            time.sleep(1)
        else:
            self._pause()

    def _renew_session(self) -> None:
        self.runtime_context = RuntimeClientContext.initialize()
        self.fabricator = TelemetryEventFabricator(self.state, self.runtime_context)

    def _ask_token_value(self) -> str:
        T = self.terminal
        T.log("Fetch the token with the Discord console snippet?")
        T.log(TOKEN_SNIPPET)
        print_cookie_help(T, TOKEN_HELP)
        if arrow_menu("Use snippet", ["Yes", "No (enter manually)"]) == 0:
            T.log("Copied to clipboard." if copy_to_clipboard(TOKEN_SNIPPET) else "Copy the snippet above manually.")
            T.log("Open https://discord.com/app in your browser, press F12 (Ctrl+Shift+I, Cmd+Option+I on a Mac), open Console, paste, press Enter.")
            T.log("A browser may refuse the paste until you type: allow pasting.")
            T.log("The snippet copies your token to the clipboard itself. Come back here and paste it below.")
        else:
            T.log("Paste your Discord account authorization token:")
        val = ""
        for _ in range(3):
            raw = secret_store.masked_input(f"  {T.COLOR_MUTED}token:{T.COLOR_RESET} ")
            if not raw.strip():
                break
            val, problem = clean_token(raw)
            if val:
                break
            T.failure("token", problem)
        return val

    def _prompt_account_token(self) -> None:
        val = self._ask_token_value()
        if val:
            if val != self.state.token:
                self.state.fetched_at = 0
            self.state.token = val
            self.state.persist()
            self.terminal.success("token", "Saved to local state")

    def _choose_cookie(self, choice: int = -1) -> None:
        T = self.terminal
        if choice < 0:
            choice = arrow_menu("Cookie", ["Auto fetch cookies", "Paste your cookie"])
        if choice == 0:
            T.log("fetching base cookies from discord.com...")
            base = fetch_base_cookies()
            if base:
                self.state.cookie = base
                self.state.persist()
                T.success("cookie", "Base cookies fetched and saved (no cf_clearance)")
                T.log(f"If Discord blocks requests later (403), use '{CREDENTIALS_MENU}' > Paste your cookie, with the cookie from the @me request.")
            else:
                T.failure("cookie", "Could not fetch cookies, choose 'Paste your cookie' instead.")
        elif choice == 1:
            self._prompt_clearance_cookie()

    def _prompt_clearance_cookie(self) -> None:
        print_cookie_help(self.terminal)
        self.terminal.log("Paste the whole cookie value, or the Copy as cURL text:")
        val = extract_cookie_header(read_pasted_line(f"  {self.terminal.COLOR_MUTED}cookie:{self.terminal.COLOR_RESET} "))
        if val:
            self.state.cookie = val
            self.state.persist()
            self.terminal.success("cookie", "Saved to local state")
        else:
            self.terminal.failure("cookie", "No cookie found in the paste, nothing was saved.")

    def _reconfigure_credentials(self) -> None:
        T = self.terminal
        old_id = extract_account_snowflake(self.state.token)
        if arrow_menu("Token", ["Keep current token", "Enter a new token"]) == 1:
            self._prompt_account_token()
            if self.state.fingerprint and extract_account_snowflake(self.state.token) != old_id:
                T.warning("fingerprint", "This token is another account, run 'Configure Executable Fingerprint' again.")
        sel = arrow_menu("Cookie", ["Keep current cookie", "Auto fetch cookies", "Paste your cookie"])
        if sel in (1, 2):
            self._choose_cookie(sel - 1)

        T.log("Refreshing analytics token from Discord...")
        try:
            self.state.fetched_at = 0
            self._synchronize_or_ask_token()
        except Exception as exc:
            T.failure("auth", str(exc))
            self._pause()
            return
        self._renew_session()
        self.state.persist()
        self._refresh_account_name()
        T.success("auth", "Credentials refreshed successfully")
        time.sleep(1)

    def _synchronize_or_ask_token(self) -> None:
        for attempt in range(3):
            try:
                synchronize_credentials(self.state, self.runtime_context.encoded_properties)
                return
            except TokenRejected as exc:
                if attempt == 2:
                    raise
                self.terminal.failure("auth", str(exc))
                if arrow_menu("Token rejected", ["Enter a new token now", "Skip"]) != 0:
                    raise TokenRejected("The account token was not changed.") from exc
                old = self.state.token
                self._prompt_account_token()
                if self.state.token == old:
                    raise TokenRejected("The account token was not changed.") from exc

    def _ensure_runtime_readiness(self) -> bool:
        if not self.state.cookie:
            self.terminal.failure("cookie", f"Missing cookie. Use '{CREDENTIALS_MENU}' in the menu to configure.")
            return False
        if self.state.requires_refresh:
            try:
                self._synchronize_or_ask_token()
            except Exception as exc:
                self.terminal.failure("auth", str(exc))
                return False
            self._renew_session()
        return bool(self.state.analytics_token)

    def _pause(self, action: str = "return to menu") -> None:
        T = self.terminal
        T.separator()
        input(f"  {T.COLOR_PRIMARY}›{T.COLOR_RESET} Press enter to {action}")

    def _ask_hours(self, label: str, default: float) -> float | None:
        T = self.terminal
        raw = input(f"  {T.COLOR_MUTED}{label} [{default:g}]:{T.COLOR_RESET} ").strip()
        if not raw:
            return default
        try:
            value = float(raw)
        except ValueError:
            T.failure("input", f"Invalid hours specified: {raw}")
            return None
        if not math.isfinite(value) or value <= 0:
            T.failure("input", "Hours must be greater than 0.")
            return None
        return value

    def _ask_number(self, label: str, current: float, low: float, high: float = math.inf, whole: bool = True) -> float:
        T = self.terminal
        rule = f"{low:g} to {high:g}" if math.isfinite(high) else f"{low:g} or more"
        shown = f"{current:d}" if whole else f"{current:g}"
        while True:
            raw = input(f"  {T.COLOR_MUTED}{label}, {rule} [{shown}]:{T.COLOR_RESET} ").strip()
            if not raw:
                return current
            try:
                if not re.fullmatch(r"[0-9]+\.?[0-9]*|\.[0-9]+", raw):
                    raise ValueError(raw)
                value = int(raw) if whole else float(raw)
            except ValueError:
                value = math.nan
            if low <= value <= high:
                return value
            T.failure("input", f"Enter a {'whole ' if whole else ''}number, {rule}.")

    def _pick_number(self, title: str, presets: list, fmt, default, ask_custom):
        options = [fmt(v) for v in presets] + ["Custom...", "Back"]
        idx = arrow_menu(title, options, start=presets.index(default) if default in presets else 0)
        if idx is None or idx == len(presets) + 1:
            return BACK_TO_MENU
        if idx == len(presets):
            return ask_custom()
        return presets[idx]

    def _ask_claim_params(self, label: str, default_games: int | None, default_hours: float):
        T = self.terminal
        total = len(self.catalog)
        T.log(f"{T.COLOR_PRIMARY}{label}{T.COLOR_RESET}")

        def custom_games() -> int | None:
            raw = input(f"  {T.COLOR_MUTED}Games count (1-{total}):{T.COLOR_RESET} ").strip()
            if not raw.isdecimal() or int(raw) < 1:
                T.failure("input", "Game count must be a whole number of at least 1.")
                return None
            return min(int(raw), total)

        game_presets = sorted({v for v in (1, 3, 5, 10, 25, 50, 100) if v < total} | {total})
        count = self._pick_number(
            "How many games?", game_presets,
            lambda v: f"All ({v})" if v == total else f"{v} game{'s' if v != 1 else ''}",
            min(default_games or total, total), custom_games,
        )
        if count == BACK_TO_MENU or count is None:
            return count
        hour_presets = [v for v in (0.5, 1.0, 2.0, 5.0, 10.0, 24.0) if v <= MAX_GAME_HOURS]

        def custom_hours() -> float | None:
            value = self._ask_hours(f"Hours per game (max {MAX_GAME_HOURS:g})", min(default_hours, MAX_GAME_HOURS))
            if value is not None and value > MAX_GAME_HOURS:
                T.failure("input", f"Hours per game is capped at {MAX_GAME_HOURS:g}.")
                return None
            return value

        hours = self._pick_number(
            "Hours per game?", hour_presets, lambda v: f"{v:g}h per game", min(default_hours, MAX_GAME_HOURS),
            custom_hours,
        )
        if hours == BACK_TO_MENU or hours is None:
            return hours
        return count, hours

    def _run_claim(self, count: int, hours: float) -> int:
        T = self.terminal
        if hours > MAX_GAME_HOURS:
            T.warning("cap", f"{hours:g}h per game exceeds the {MAX_GAME_HOURS:g}h limit, using {MAX_GAME_HOURS:g}h.")
            hours = MAX_GAME_HOURS
        selected_titles = self._filter_title_selection(count)
        if not selected_titles:
            T.failure("catalog", "No titles selected.")
            return 0

        duration_ms = int(hours * 3600 * 1000)
        total_aggregate = len(selected_titles) * hours
        print()
        T.log(f"Submitting {T.COLOR_PRIMARY}{hours:g}h{T.COLOR_TEXT} across {T.COLOR_PRIMARY}{len(selected_titles)}{T.COLOR_TEXT} titles ({total_aggregate:,.1f}h total)")
        T.separator()

        engine = IngestionPipeline(self.fabricator, self.terminal)
        accepted = engine.execute_stream(
            selected_titles,
            lambda title: self.fabricator.assemble_complete_session(title, duration_ms)
        )

        picked = {title.title_id for title in selected_titles}
        accepted_ids = set(engine.accepted_ids)
        self.state.used_games = [gid for gid in self.state.used_games if gid not in picked or gid in accepted_ids]

        print()
        T.success("completed", f"{accepted}/{len(selected_titles)} titles processed ({accepted * hours:,.1f}h total)")
        self.state.total_games_claimed += accepted
        self.state.total_hours_claimed += accepted * hours
        self.state.persist()

        T.log(f"{T.COLOR_MUTED}note: discord badge progression updates every 24-48h on analytics sync.{T.COLOR_RESET}")
        return accepted

    def trigger_playtime_ingestion(self, default_games: int | None = None, default_hours: float = 1.0, label: str = "Game Time") -> None:
        if not self._ensure_runtime_readiness():
            self._pause()
            return
        self.terminal.display_header()
        params = self._ask_claim_params(label, default_games, default_hours)
        if params == BACK_TO_MENU:
            return
        if params:
            self._run_claim(*params)
        self._pause()

    def _load_game_time(self) -> Any:
        T = self.terminal
        if self.game_time is not None:
            return self.game_time
        if not GAMETIME_SCRIPT.is_file():
            T.failure("game time", f"missing: {GAMETIME_SCRIPT}")
            return None
        name = "notorious_maxer_gametime"
        try:
            spec = importlib.util.spec_from_file_location(name, GAMETIME_SCRIPT)
            if spec is None or spec.loader is None:
                raise ImportError("not a loadable python file")
            module = importlib.util.module_from_spec(spec)
            sys.modules[name] = module
            spec.loader.exec_module(module)
            module.setup(SimpleNamespace(
                is_safe_binary_name=is_safe_binary_name,
                is_native_termux=is_native_termux,
                arrow_menu=arrow_menu,
                menu_capacity=menu_capacity,
                BACK_TO_MENU=BACK_TO_MENU,
                MAX_GAME_HOURS=MAX_GAME_HOURS,
                GAME_TIME_MENU=GAME_TIME_MENU,
            ))
            self.game_time = module.GameTime(self)
        except Exception as exc:
            sys.modules.pop(name, None)
            T.failure("game time", f"could not load {GAMETIME_SCRIPT}: {exc}")
            return None
        return self.game_time

    def game_time_menu(self) -> None:
        game_time = self._load_game_time()
        if game_time is None:
            self._pause()
            return
        game_time.game_time_menu()

    def _stream_goal(self) -> tuple[int, str, str]:
        T = self.terminal
        badge, done = {}, math.nan
        try:
            badges = self._fetch_badges(self.runtime_context.encoded_properties)
            badge = next(b for b in badges if isinstance(b, dict) and b.get("badge_id") == STREAMING_BADGE_ID)
            done = float(badge["progress"][0]["current"])
        except Exception:
            pass
        source = ""
        if not math.isfinite(done):
            badge, done = {}, self._streamer_totals()[0]
            source = " (from the hours counted here)"
        try:
            numbers = {name: n for n, name, _ in STREAM_TIERS}
            tiers = [(numbers.get(str(t["name"]), n), str(t["name"]), float(t["requirements"][0]["threshold"]), t.get("key"))
                     for n, t in enumerate(badge["tiers"], 1)]
        except Exception:
            tiers = []
        tiers = tiers or [(n, name, float(req), None) for n, name, req in STREAM_TIERS]
        keyed = {t[3]: t for t in tiers if t[3] is not None}
        upcoming = keyed.get(badge.get("next_tier"))
        if upcoming is None or upcoming[2] <= done:
            upcoming = next((t for t in tiers if t[2] > done), None)
        reached = tiers[:tiers.index(upcoming)] if upcoming else tiers
        now = f"Tier {reached[-1][0]} {reached[-1][1]}" if reached else "no tier yet"
        line = f"{T.COLOR_PRIMARY}Streaming{T.COLOR_RESET} · {now} · {done:,.1f}h streamed{source}"
        if upcoming is None:
            return 0, "", f"{line} · highest tier reached"
        minutes = max(1, math.ceil(round((upcoming[2] - done) * 60, 6)))
        return minutes, f"Tier {upcoming[0]}", f"{line} · Tier {upcoming[0]} {upcoming[1]} at {upcoming[2]:,g}h, {minutes:,d} minutes to go"

    def _stream_settings(self) -> AccountSessionState:
        s = self.state
        for name, low, high in (("stream_mode", 1, len(STREAM_MODES)), ("stream_break_min", 15, STREAM_BREAK_MAX),
                                ("stream_own_hours", 0.25, 10), ("stream_own_break_min", 15, STREAM_BREAK_MAX)):
            value = getattr(s, name)
            kind = (int, float) if name == "stream_own_hours" else int
            if isinstance(value, bool) or not isinstance(value, kind) or not low <= value <= high:
                setattr(s, name, getattr(AccountSessionState, name))
        if not (isinstance(s.stream_channel_id, str) and re.fullmatch(r"[0-9]{17,21}", s.stream_channel_id)):
            s.stream_channel_id = ""
        if not s.stream_channel_id:
            s.stream_channel_name = "Not set"
        elif not (isinstance(s.stream_channel_name, str) and s.stream_channel_name):
            s.stream_channel_name = f"ID {s.stream_channel_id}"
        if not isinstance(s.stream_debug, bool):
            s.stream_debug = False
        return s

    def _stream_args(self, mode: int, minutes: int = 0, tier: str = "") -> tuple[list[str], str]:
        s = self._stream_settings()
        args, plan = ["--mode", str(mode)], STREAM_MODES[mode - 1][0]
        if mode == 1:
            args += ["--minutes", str(minutes), "--break", str(s.stream_break_min)]
            plan += f" · {minutes:,d} min{f' to {tier}' if tier else ''}" if minutes else " · until you stop it"
        elif mode == 5:
            args += ["--hours", f"{s.stream_own_hours:g}", "--break", str(s.stream_own_break_min)]
            plan += f" · {s.stream_own_hours:g}h on, {s.stream_own_break_min} min break"
        if s.stream_channel_id:
            args += ["--channel", s.stream_channel_id]
        if s.stream_debug:
            args += ["--debug"]
        return args, f"{plan} · voice channel {s.stream_channel_name}"

    def _pick_stream_channel(self) -> bool:
        T = self.terminal
        s = self.state
        idx = arrow_menu("Voice channel", ["Pick from your servers...", "Channel ID or link...", "Back"])
        if idx == 0:
            picked = self._pick_server_channel()
            if picked:
                s.stream_channel_id, s.stream_channel_name = picked
                return True
        elif idx == 1:
            while True:
                raw = input(f"  {T.COLOR_MUTED}Voice channel ID or link, blank keeps {s.stream_channel_name}:{T.COLOR_RESET} ").strip()
                if not raw:
                    return bool(s.stream_channel_id)
                channel = voice_channel_ref(raw)
                if channel:
                    s.stream_channel_id, s.stream_channel_name = channel, f"ID {channel}"
                    return True
                T.failure("input", "Enter a voice channel ID (17 to 21 digits) or a discord.com/channels/... link.")
        return False

    def _pick_server_channel(self) -> tuple[str, str] | None:
        T = self.terminal
        props = self.runtime_context.encoded_properties if self.runtime_context else ""

        def why(exc: Exception) -> str:
            if isinstance(exc, urllib.error.HTTPError):
                return f"HTTP {exc.code}"
            return "no connection to Discord" if isinstance(exc, OSError) else "Discord sent an unexpected answer"

        T.log("Loading your servers...")
        try:
            guilds, after = [], ""
            for _ in range(GUILD_PAGES_MAX):
                page = self._discord_get(f"{DISCORD_USERS_API}/@me/guilds?limit=200{after}", props)
                guilds += page
                if len(page) < 200:
                    break
                after = f"&after={max(int(g['id']) for g in page)}"
            guilds = sorted(((str(g["id"]), str(g.get("name") or g["id"])) for g in guilds), key=lambda g: g[1].lower())
        except Exception as exc:
            T.failure("servers", f"could not load your servers ({why(exc)})")
            self._pause("go back")
            return None
        if not guilds:
            T.failure("servers", "this account is not in any server")
            self._pause("go back")
            return None
        while True:
            pick = arrow_menu("Your servers", [g[1] for g in guilds] + ["Back"])
            if pick is None or pick == len(guilds):
                return None
            guild_id, guild_name = guilds[pick]
            try:
                channels = self._discord_get(f"{DISCORD_GUILDS_API}/{guild_id}/channels", props)
                folders = {c.get("id"): c.get("position") or 0 for c in channels if c.get("type") == 4}
                voice = sorted((c for c in channels if c.get("type") in (2, 13)),
                               key=lambda c: (folders.get(c.get("parent_id"), -1), c.get("position") or 0))
                voice = [(str(c["id"]), str(c.get("name") or c["id"]) + (" (stage)" if c["type"] == 13 else "")) for c in voice]
            except Exception as exc:
                T.failure("servers", f"could not load the channels of {guild_name} ({why(exc)})")
                continue
            if not voice:
                T.warning("servers", f"{guild_name} has no voice channel this account can see, pick another server")
                continue
            pick = arrow_menu(f"Voice channels in {guild_name}", [name for _, name in voice] + ["Back"])
            if pick is not None and pick < len(voice):
                return voice[pick][0], f"{guild_name} / {voice[pick][1]}"

    def _pick_stream_minutes(self, minutes: int) -> int | None:
        options = ["Until I stop it", "Custom minutes...", "Back"]
        if minutes:
            options.insert(0, f"Until the next tier ({minutes:,d} min)")
        idx = arrow_menu("How long?", options)
        if idx is None or options[idx] == "Back":
            return None
        if options[idx] == "Until I stop it":
            return 0
        if options[idx] == "Custom minutes...":
            return self._ask_number("Minutes that count for the badge", minutes or 60, 1, STREAM_BREAK_MAX)
        return minutes

    def _pick_stream_account(self) -> bool:
        accounts = list_accounts(self._account_props())
        if len(accounts) < 2:
            return True
        here = extract_account_snowflake(self.state.token)
        start = next((i for i, a in enumerate(accounts) if a["id"] == here), 0)
        self.terminal.display_header()
        print()
        pick = self._account_menu("Stream on which account?", accounts, start=start)
        print()
        if pick is None:
            return False
        if accounts[pick]["id"] != here and not self._swap_to(accounts[pick]["path"]):
            self._pause()
            return False
        return True

    def trigger_streaming(self) -> None:
        T = self.terminal
        if not self._ensure_runtime_readiness():
            self._pause()
            return
        if not self._pick_stream_account():
            return
        T.display_header()
        minutes, tier, goal = self._stream_goal()
        s = self._stream_settings()
        sel = 0
        while True:
            T.display_header()
            T.log(goal)
            print()
            rows = [("start", "Start streaming"), ("mode", f"Mode · {STREAM_MODES[s.stream_mode - 1][0]}"),
                    ("channel", f"Voice channel · {s.stream_channel_name}")]
            if s.stream_mode == 1:
                rows.append(("break", f"Break after {STREAM_CAP_HOURS}h · {s.stream_break_min} min"))
            if s.stream_mode == 5:
                rows.append(("rhythm", f"Hours and break · {s.stream_own_hours:g}h on, {s.stream_own_break_min} min break"))
            rows.append(("debug", f"Debug log · {'on' if s.stream_debug else 'off'}"))
            rows.append(("back", "Back to Main menu"))
            idx = arrow_menu("Streaming", [label for _, label in rows], start=sel)
            if idx is None or rows[idx][0] == "back":
                return
            sel, row = idx, rows[idx][0]
            if row == "start":
                if not s.stream_channel_id:
                    T.log("Pick a voice channel before starting the stream.")
                    if self._pick_stream_channel():
                        s.persist()
                    if not s.stream_channel_id:
                        continue
                chosen = self._pick_stream_minutes(minutes) if s.stream_mode == 1 else 0
                if chosen is None:
                    continue
                self.run_gateway_live_streamer(*self._stream_args(s.stream_mode, chosen, tier if chosen == minutes else ""))
                return
            if row == "mode":
                pick = arrow_menu("Mode", [text for _, text in STREAM_MODES] + ["Back"], start=s.stream_mode - 1)
                if pick is None or pick == len(STREAM_MODES):
                    continue
                s.stream_mode = pick + 1
            elif row == "channel":
                self._pick_stream_channel()
            elif row == "break":
                s.stream_break_min = self._ask_number(f"Break after {STREAM_CAP_HOURS}h in minutes", s.stream_break_min, 15, STREAM_BREAK_MAX)
            elif row == "rhythm":
                s.stream_own_hours = self._ask_number("Hours per round", s.stream_own_hours, 0.25, 10, whole=False)
                s.stream_own_break_min = self._ask_number("Break per round in minutes", s.stream_own_break_min, 15, STREAM_BREAK_MAX)
            elif row == "debug":
                s.stream_debug = not s.stream_debug
            s.persist()

    def level_up_all(self) -> None:
        T = self.terminal
        if not self._ensure_runtime_readiness():
            self._pause()
            return
        T.display_header()
        T.log("Level up all: press enter to accept each default")
        T.warning("game time", f"not included here, run it from '{GAME_TIME_MENU}' in the main menu.")
        print()
        variety_params = self._ask_claim_params("Game Variety", None, VARIETY_DEFAULT_HOURS)
        if variety_params == BACK_TO_MENU:
            return
        if not variety_params:
            self._pause()
            return
        print()
        minutes, tier, goal = self._stream_goal()
        T.log(goal)
        stream = arrow_menu("Stream in this run?", [
            f"Stream to the next tier ({minutes:,d} min)" if minutes else "Stream until you stop it",
            "Skip streaming",
            "Back to Main menu",
        ])
        if stream is None or stream == 2:
            return
        if stream == 0:
            s = self._stream_settings()
            if not s.stream_channel_id:
                T.log("Pick a voice channel for streaming:")
                if self._pick_stream_channel():
                    s.persist()
                if not s.stream_channel_id:
                    return

        print()
        T.separator()
        T.log(f"{T.COLOR_PRIMARY}Game Variety{T.COLOR_RESET}")
        self._run_claim(*variety_params)
        if stream == 0:
            T.separator()
            T.log(f"{T.COLOR_PRIMARY}Streaming{T.COLOR_RESET}")
            self.run_gateway_live_streamer(*self._stream_args(1, minutes, tier))
        else:
            self._pause()

    def _filter_title_selection(self, desired_amount: int, shuffle: bool = False) -> list[DetectableTitle]:
        existing_pool = {item.title_id for item in self.catalog}
        used = set(self.state.used_games)
        unprocessed = [item.title_id for item in self.catalog if item.title_id not in used]
        if shuffle:
            random.shuffle(unprocessed)
        processed = [gid for gid in self.state.used_games if gid in existing_pool]

        if len(unprocessed) >= desired_amount:
            chosen = unprocessed[:desired_amount]
        else:
            chosen = unprocessed
            if processed:
                needed = desired_amount - len(chosen)
                chosen.extend(processed[:needed])

        chosen_set = set(chosen)
        self.state.used_games = [gid for gid in self.state.used_games if gid not in chosen_set] + chosen
        registry = {item.title_id: item for item in self.catalog}
        return [registry[gid] for gid in chosen if gid in registry]

    def configure_executable_fingerprint(self) -> None:
        T = self.terminal
        account_id = extract_account_snowflake(self.state.token)
        if not account_id:
            T.failure("fingerprint", "Valid token required to derive user identity.")
            self._pause()
            return
        if os.name != "nt":
            T.failure("fingerprint", "Fingerprint generation requires Windows OS.")
            self._pause()
            return

        T.log("Generate executable fingerprint bound to account and machine.")
        T.log(f"Account Snowflake: {T.COLOR_PRIMARY}{account_id}{T.COLOR_RESET}")
        T.log("Provide an executable (.exe) path or active game Process ID (PID):")
        raw_input = input(f"  {T.COLOR_MUTED}path or PID:{T.COLOR_RESET} ").strip().strip('"')
        if not raw_input:
            T.log("Operation cancelled.")
            time.sleep(1)
            return

        target_pid = int(raw_input) if raw_input.isdecimal() else 0
        target_path = "" if target_pid else raw_input
        if target_path and not Path(target_path).exists():
            T.failure("fingerprint", f"File path does not exist: {target_path}")
            self._pause()
            return

        T.log("Generating signature via PowerShell PE analyzer...")
        try:
            signature = build_binary_signature(account_id, file_path=target_path, active_pid=target_pid)
        except Exception as exc:
            T.failure("fingerprint", str(exc))
            self._pause()
            return

        self.state.fingerprint = signature
        self.state.persist()
        T.success("fingerprint", f"Assigned ({len(signature)} chars) · saved to state")
        time.sleep(1.5)

    def inspect_profile(self) -> None:
        T = self.terminal
        if not self.state.token:
            T.failure("auth", "No user token configured.")
            self._pause("continue")
            return

        T.log("Retrieving profile data from Discord...")
        uid = extract_account_snowflake(self.state.token)
        encoded_props = self.runtime_context.encoded_properties if self.runtime_context else ""
        if not uid:
            try:
                probe_request = urllib.request.Request(
                    REST_IDENTITY_URL,
                    headers={
                        "authorization": self.state.token,
                        "user-agent": USER_AGENT_IDENTIFIER,
                        "x-super-properties": encoded_props,
                    },
                )
                with urllib.request.urlopen(probe_request, timeout=10) as resp:
                    uid = json.loads(resp.read().decode("utf-8")).get("id", "")
            except Exception:
                pass

        if not uid:
            T.failure("profile", f"Could not read the account ID, check the token in '{CREDENTIALS_MENU}' and the internet connection.")
            self._pause("continue")
            return

        target_url = f"{DISCORD_USERS_API}/{uid}/profile?with_mutual_guilds=false&with_mutual_friends_count=false"
        try:
            profile_payload = self._discord_get(target_url, encoded_props)
            user_obj = profile_payload.get("user", {})
            badges_list = profile_payload.get("badges", [])
            T.separator()
            user_handle = user_obj.get("username", "Unknown")
            global_name = user_obj.get("global_name")
            display_name = f"{global_name} (@{user_handle})" if global_name else f"@{user_handle}"
            T.success("account", f"{display_name} · ID: {uid}")

            if badges_list:
                T.log(f"Profile Badges ({len(badges_list)}):")
                for badge in badges_list:
                    bid = badge.get("id", "badge")
                    desc = badge.get("description", "")
                    T.log(f"  {T.COLOR_PRIMARY}•{T.COLOR_RESET} {T.COLOR_TEXT}{bid}{T.COLOR_RESET}: {desc}")
            else:
                T.log("No public badges equipped on profile.")
            self._show_badge_progress(encoded_props)
        except Exception as exc:
            T.failure("profile", f"Failed to retrieve profile: {exc}")

        self._pause("continue")

    def _discord_get(self, url: str, encoded_props: str):
        request = urllib.request.Request(
            url,
            headers={
                "authorization": self.state.token,
                "user-agent": USER_AGENT_IDENTIFIER,
                "x-super-properties": encoded_props,
                "x-discord-locale": CLIENT_LOCALE,
                "accept-language": "en-US,en;q=0.9",
            },
        )
        with urllib.request.urlopen(request, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def _fetch_badges(self, encoded_props: str) -> list:
        return self._discord_get(f"{DISCORD_USERS_API}/@me/badges", encoded_props).get("badges") or []

    def _show_badge_progress(self, encoded_props: str) -> None:
        T = self.terminal
        try:
            badges = self._fetch_badges(encoded_props)
        except urllib.error.HTTPError as exc:
            T.log(f"{T.COLOR_MUTED}Badge progress is not available (HTTP {exc.code}).{T.COLOR_RESET}")
            return
        except Exception as exc:
            T.log(f"{T.COLOR_MUTED}Badge progress is not available ({exc}).{T.COLOR_RESET}")
            return
        rows = badge_progress(badges)
        if not rows:
            return
        T.log("Badge progress:")
        for _, line, _ in rows:
            T.log(f"  {T.COLOR_PRIMARY}•{T.COLOR_RESET} {line}")

    def run_gateway_live_streamer(self, args: list[str], plan: str) -> None:
        C = self.stream_console
        account = extract_account_snowflake(self.state.token)
        running = self.streamers.get(account)
        if running is not None and running.poll() is None:
            C.warn("streamer", "already running for this account in its window, stop it there first (type end, then press enter to close it)")
            self._pause()
            return
        proc = self._open_streamer(args)
        if proc is not None:
            self.streamers[account] = proc
            C.info(plan)
            C.info("The stream and its hour totals are handled in the streamer window.")
            C.info("Once it is live, use 'Start Watcher' in the main menu so the alt watches it.")
        self._pause()

    def _ensure_system_deps(self) -> None:
        C = self.stream_console
        if auto_install is None:
            C.warn("streamer", "lib/auto_install.py is missing.")
            return
        auto_install.refresh_path()
        need = auto_install.missing(STREAMER_NODE_MIN)
        if not need:
            return
        where = ("Homebrew" if sys.platform == "darwin" else ("winget" if os.name == "nt" and shutil.which("winget") else "administrator/root rights"))
        C.warn("streamer", f"missing or too old on this system: {', '.join(need)}. Notorious maxer can install them using {where}.")
        note = auto_install.upgrade_note()
        if note:
            C.warn("streamer", note)
        if arrow_menu("Install now?", ["Yes, install automatically", "No, I will install them myself"]) != 0:
            return
        def log(level: str, msg: str) -> None:
            if level == "info":
                C.info(msg)
            else:
                {"ok": C.ok, "warn": C.warn, "err": C.err}[level]("install", msg)
        auto_install.install(need, log, runner=run_with_loader)
        left = auto_install.missing(STREAMER_NODE_MIN)
        if left:
            C.err("install", f"still missing: {', '.join(left)}." + (" You may need to restart this terminal, or install manually:" if os.name == "nt" else " Install manually:"))
            for line in auto_install.manual_help(left):
                C.info(line)
        else:
            C.ok("install", f"installed {', '.join(need)}")

    def _streamer_preflight(self) -> str | None:
        C = self.stream_console
        if is_native_termux():
            C.err("streamer", "the streamer does not run in plain Termux; run inside proot-distro Debian instead.")
            return None
        if not STREAMER_SCRIPT.is_file():
            C.warn("streamer", f"missing: {STREAMER_SCRIPT} (put Streamer.js in the Streamer folder next to NotoriousMaxer.py)")
            return None
        linux = sys.platform.startswith("linux")
        arch = platform.machine() if linux or os.name == "nt" else ""
        if arch.lower() in ("x86_64", "amd64", "aarch64", "arm64"):
            arch = "32-bit" if linux and struct_size_is_32() else ""
            node = shutil.which("node") if linux and not arch else None
            if node:
                try:
                    out = subprocess.run([node, "-p", "process.arch"], capture_output=True, text=True, timeout=15).stdout.strip()
                except Exception:
                    out = ""
                arch = out if out in ("ia32", "arm") else ""
        if arch:
            C.err("streamer", f"the streamer needs a 64-bit system (x86_64 or arm64), this one is {arch}")
            return None
        if linux and is_musl():
            C.err("streamer", "the streamer does not run on musl systems such as Alpine (its video library needs glibc), "
                              "use a glibc distro like Debian 13 or Ubuntu 24.04")
            return None
        if sys.platform.startswith("linux") and platform.machine() in ("x86_64", "aarch64"):
            try:
                libc = (os.confstr("CS_GNU_LIBC_VERSION") or "").split()
                glibc = tuple(int(x) for x in libc[1].split(".")[:2]) if len(libc) == 2 and libc[0] == "glibc" else ()
            except (ValueError, OSError, IndexError):
                glibc = ()
            if glibc and glibc < STREAMER_GLIBC_MIN:
                C.err("streamer", f"this system has glibc {glibc[0]}.{glibc[1]}, the streamer's WebRTC module needs glibc "
                                  f"{STREAMER_GLIBC_MIN[0]}.{STREAMER_GLIBC_MIN[1]} or newer (Debian 13, Ubuntu 24.04, Fedora 39 or newer)")
                return None
        ff_env = os.environ.get("FFMPEG_PATH")
        if ff_env:
            try:
                ff_runs = subprocess.run([ff_env, "-version"], capture_output=True, timeout=15).returncode == 0
            except Exception:
                ff_runs = False
            if not ff_runs:
                C.err("streamer", f"FFMPEG_PATH points to {ff_env}, which was not found or does not run. Fix or remove FFMPEG_PATH and run Notorious maxer again")
                return None
        self._ensure_system_deps()
        node = shutil.which("node")
        if not node:
            C.err("streamer", f"Node.js was not found on PATH, install Node.js {STREAMER_NODE_MIN[0]}.{STREAMER_NODE_MIN[1]} or newer from https://nodejs.org and run Notorious maxer again")
            return None
        out, why = "", ""
        try:
            done = subprocess.run([node, "--version"], capture_output=True, text=True, timeout=15)
            out = done.stdout.strip()
            if done.returncode:
                why = next((line.strip() for line in (done.stderr or "").splitlines() if line.strip()), f"exit code {done.returncode}")
            version = tuple(int(part) for part in out.lstrip("v").split(".")[:2])
        except subprocess.TimeoutExpired:
            why, version = "no answer within 15 seconds", ()
        except OSError as exc:
            why, version = exc.strerror or str(exc), ()
        except Exception:
            version = ()
        if why:
            C.err("streamer", f"Node.js at {node} does not start ({why}). Repair or reinstall Node.js and run Notorious maxer again")
            return None
        if version and version < STREAMER_NODE_MIN:
            C.err("streamer", f"Node.js {out} is too old, the streamer needs Node.js {STREAMER_NODE_MIN[0]}.{STREAMER_NODE_MIN[1]} or newer")
            return None

        def pinned(package: str) -> bool:
            try:
                manifest = json.loads((STREAMER_DIR / "node_modules" / package / "package.json").read_text(encoding="utf-8"))
                return manifest.get("version") == STREAMER_PINS[package]
            except (OSError, ValueError, AttributeError):
                return False

        missing = [p for p in STREAMER_PACKAGES if not pinned(p)]
        if missing:
            npm = shutil.which("npm")
            specs = [f"{p}@{STREAMER_PINS[p]}" for p in missing]
            if not npm:
                C.err("streamer", f"npm was not found, run in {STREAMER_DIR}: npm install {' '.join(specs)}")
                return None
            if not (STREAMER_DIR / "package-lock.json").is_file():
                lock_cmd = [npm, "install", "--package-lock-only", "--ignore-scripts", "--prefix", str(STREAMER_DIR),
                            "--no-audit", "--no-fund"]
                if not (STREAMER_DIR / "package.json").is_file():
                    lock_cmd += specs
                try:
                    run_with_loader("dependency list", lock_cmd, cwd=str(STREAMER_DIR), timeout=300, prefix="Resolving ")
                except Exception:
                    pass
            cmd = [npm, "install", "--prefix", str(STREAMER_DIR), "--no-audit", "--no-fund"]
            if not (STREAMER_DIR / "package.json").is_file():
                cmd += specs
            try:
                result = run_with_loader(", ".join(missing), cmd, cwd=str(STREAMER_DIR), timeout=900)
            except Exception as exc:
                C.err("streamer", f"npm install failed: {exc}")
                return None
            if result.returncode != 0:
                lines = [ln.strip() for ln in (result.stdout or "").splitlines() if ln.strip()]
                errors = [ln for ln in lines if re.match(r"npm (error|ERR!)", ln) and "complete log" not in ln]
                tail = (errors[:4] or lines[-3:])
                C.err("streamer", f"npm install failed, run in {STREAMER_DIR}: npm install {' '.join(specs)}")
                for line in tail:
                    C.info(line)
                return None
            C.ok("streamer", f"installed {', '.join(missing)}")
        ffmpeg = os.environ.get("FFMPEG_PATH") or shutil.which("ffmpeg")
        if not ffmpeg:
            C.err("streamer", "ffmpeg was not found on PATH, the streamer needs it to make the video feed. Install it from https://ffmpeg.org/download.html and run Notorious maxer again")
            return None
        try:
            ff_version = subprocess.run([ffmpeg, "-version"], capture_output=True, text=True, timeout=15).stdout.split("\n", 1)[0]
        except Exception:
            ff_version = ""
        try:
            encoders = subprocess.run([ffmpeg, "-hide_banner", "-encoders"], capture_output=True, text=True, timeout=15).stdout
        except Exception:
            encoders = ""
        if encoders and " libx264 " not in encoders:
            C.err("streamer", "this ffmpeg has no libx264 encoder, the stream needs it. Install a full ffmpeg build (Fedora: ffmpeg from "
                              "RPM Fusion instead of ffmpeg-free, openSUSE: ffmpeg from Packman) and run Notorious maxer again")
            return None
        dev = re.match(r"ffmpeg version (N-\S+)", ff_version)
        if dev:
            C.warn("streamer", f"ffmpeg {dev.group(1)} is a development build, the stream usually fails with it. "
                               "Install a release build of ffmpeg if the stream keeps restarting")
        return node

    def _run_in_current_terminal(self, cmd: list[str], cwd: Path, label: str,
                                 extra_env: dict[str, str] | None = None) -> int:
        C = self.stream_console
        run_env = {**os.environ, **extra_env} if extra_env else None
        C.info(f"Running {label} in this terminal. Type end (or Ctrl+C) to stop and return to the menu.")
        prev_sigint = signal.signal(signal.SIGINT, signal.SIG_IGN)
        try:
            return subprocess.call(cmd, cwd=str(cwd), env=run_env)
        except OSError as exc:
            C.err(label, f"could not start ({exc})")
            return 1
        finally:
            signal.signal(signal.SIGINT, prev_sigint)

    def _open_streamer(self, args: Sequence[str] = ()):
        C = self.stream_console
        node = self._streamer_preflight()
        if not node:
            return None
        cmd = [node, str(STREAMER_SCRIPT)]
        account = extract_account_snowflake(self.state.token)
        if account.isdigit():
            cmd += ["--expect", account]
        cmd += args
        terminal = None
        ffmpeg = os.environ.get("FFMPEG_PATH")
        env = f"env FFMPEG_PATH={shlex.quote(ffmpeg)} " if ffmpeg else ""
        manual = f"run it in another terminal, it asks for this account's token once: cd \"{STREAMER_DIR}\" && {env}{shlex.quote(node)} Streamer.js {' '.join(cmd[2:])}".rstrip()
        if os.name != "nt":
            terminal = find_terminal_posix()
            if not terminal:
                choice = arrow_menu(
                    "No separate terminal window available. Run streamer right here?",
                    ["Yes, run here in this terminal (recommended on Termux)", "No, show the manual command"],
                )
                if choice == 0:
                    handed = self._hand_token_to_streamer()
                    try:
                        if handed:
                            C.ok("streamer", "starting here with this account's token")
                        self._run_in_current_terminal(cmd, STREAMER_DIR, "streamer", {"FFMPEG_PATH": ffmpeg} if ffmpeg else None)
                    finally:
                        self._drop_streamer_handoff()
                    return None
                C.warn("streamer", manual)
                if not os.environ.get("TMUX"):
                    C.info("Tip: start Notorious maxer inside tmux and it opens the streamer in a new tmux window by itself.")
                return None
        handed = self._hand_token_to_streamer()
        where = "a new window"
        try:
            if os.name == "nt":
                proc = subprocess.Popen(cmd, cwd=str(STREAMER_DIR), creationflags=subprocess.CREATE_NEW_CONSOLE)
            else:
                proc, where = open_terminal_posix(terminal, cmd, str(STREAMER_DIR), "streamer", {"FFMPEG_PATH": ffmpeg} if ffmpeg else None)
        except OSError as exc:
            self._drop_streamer_handoff()
            C.err("streamer", f"could not open a terminal window ({exc})")
            if terminal:
                C.warn("streamer", manual)
            return None
        except BaseException:
            self._drop_streamer_handoff()
            raise
        if handed:
            C.ok("streamer", f"opened in {where} with this account's token")
        else:
            C.ok("streamer", f"opened in {where}, it asks for the account token there once (saved to Streamer/streamertoken2.json)")
        return proc

    def _hand_token_to_streamer(self) -> bool:
        token = (self.state.token or "").strip()
        if not token:
            return False
        if getattr(self, "_handoff_timer", None):
            self._handoff_timer.cancel()
        self._drop_streamer_handoff()
        try:
            fd = os.open(STREAMER_HANDOFF, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                if os.name == "nt":
                    secret_store.restrict_file(STREAMER_HANDOFF, force=True)
                fh.write(json.dumps({"token": token}))
        except OSError as exc:
            self._drop_streamer_handoff()
            self.stream_console.warn("streamer", f"could not pass the token to the streamer ({exc}), it asks for it instead")
            return False
        timer = self._handoff_timer = threading.Timer(STREAMER_HANDOFF_TTL, self._drop_streamer_handoff)
        timer.daemon = True
        timer.start()
        atexit.register(self._drop_streamer_handoff)
        return True

    @staticmethod
    def _drop_streamer_handoff() -> None:
        try:
            STREAMER_HANDOFF.unlink()
        except OSError:
            pass

    def _streamer_totals(self) -> tuple[float, int]:
        try:
            data = json.loads(STREAMER_STATS.read_text(encoding="utf-8"))
            hours = float(data.get("totalHours") or 0.0)
            if not math.isfinite(hours):
                raise ValueError(hours)
            return hours, int(data.get("sessions") or 0)
        except Exception:
            return self.state.total_stream_hours_claimed, self.state.total_stream_sessions

    def _watcher_preflight(self):
        C = self.stream_console
        absent = [name for name in WATCHER_FILES if not (WATCHER_DIR / name).is_file()]
        if absent:
            C.warn("watcher", f"missing in {WATCHER_DIR}: {', '.join(absent)} (the watcher needs all of {', '.join(WATCHER_FILES)})")
            return None
        target = extract_account_snowflake(self.state.token)
        if not target:
            C.err("watcher", "could not read this account's id from the token")
            return None
        pip = "py -3 -m pip" if os.name == "nt" else f'"{sys.executable}" -m pip'
        for package in WATCHER_PACKAGES:
            usable = importlib.util.find_spec(package) is not None
            if usable and package == "davey":
                try:
                    usable = subprocess.run([sys.executable, "-c", DAVEY_PROBE], capture_output=True, timeout=60).returncode == 0
                except subprocess.SubprocessError:
                    usable = False
            if usable:
                continue
            if package == "davey" and os.name == "nt" and sysconfig.get_platform() == "win-arm64":
                C.err("watcher", "the Watcher needs 64-bit x86 Python on Windows (davey has no build for Windows on ARM)")
                return None
            if package == "davey" and os.name == "nt" and sys.version_info < (3, 11):
                C.err("watcher", "the Watcher needs Python 3.11 or newer on Windows (davey has no build for older Python)")
                return None
            if package == "davey" and is_native_termux():
                C.err("watcher", "the Watcher does not run in plain Termux (davey has no Android build), "
                                 "run it inside proot-distro Debian like the streamer")
                return None
            spec = "davey>=0.2.0" if package == "davey" else package
            if not _install_package(spec):
                hint = "use a virtual environment" if SYSTEM_PYTHON_POSIX else f'run: {pip} install "{spec}"'
                C.err("watcher", f"could not install {spec}, {hint}")
                return None
            C.ok("watcher", f"installed {package}")
            importlib.invalidate_caches()
        return target

    def _open_watcher(self):
        C = self.stream_console
        target = self._watcher_preflight()
        if not target:
            return None
        cmd = [sys.executable, str(WATCHER_SCRIPT), target]
        manual = f"run it in another terminal, it asks for the alt account's token once: \"{sys.executable}\" \"{WATCHER_SCRIPT}\" {target}"
        terminal = None
        if os.name != "nt":
            terminal = find_terminal_posix()
            if not terminal:
                choice = arrow_menu(
                    "No separate terminal window available. Run watcher right here?",
                    ["Yes, run here in this terminal (recommended on Termux)", "No, show the manual command"],
                )
                if choice == 0:
                    C.ok("watcher", "starting here — enter your ALT account token once when asked (saved to Watcher/watcher_session.json)")
                    self._run_in_current_terminal(cmd, WATCHER_DIR, "watcher")
                    return None
                C.warn("watcher", manual)
                return None
        where = "a new window"
        try:
            if os.name == "nt":
                proc = subprocess.Popen(cmd, cwd=str(WATCHER_DIR), creationflags=subprocess.CREATE_NEW_CONSOLE)
            else:
                proc, where = open_terminal_posix(terminal, cmd, str(WATCHER_DIR), "watcher")
        except OSError as exc:
            C.err("watcher", f"could not open a terminal window ({exc})")
            if terminal:
                C.warn("watcher", manual)
            return None
        C.ok("watcher", f"opened in {where}, it asks for an ALT account token there once, the alt is the one that watches (hidden, saved to Watcher/watcher_session.json)")
        return proc

    def start_watcher(self) -> None:
        T = self.terminal
        T.display_header()
        T.log(f"{T.COLOR_PRIMARY}Start Watcher{T.COLOR_RESET}")
        running = getattr(self, "watcher_proc", None)
        if running is not None and running.poll() is None:
            T.warning("watcher", "The watcher is already running in another window.")
            self._pause()
            return
        T.log("Opens the watcher on an ALT account. It joins the voice channel of this account and watches its stream.")
        T.log("The alt must be in the server the stream runs in, the streamer window shows it. The watcher asks for the alt's token in its own window.")
        T.log("Start streaming on this account (Streaming in the main menu, or Go Live in the Discord app), the watcher then finds the stream by itself.")
        T.log("If it cannot find it within 15s it asks for the server and voice channel IDs.")
        self.watcher_proc = self._open_watcher()
        self._pause()

    def _account_summary(self) -> str:
        T = self.terminal
        saved = sum(1 for slot in account_slots() if read_slot_token(slot))
        more = f"{T.COLOR_MUTED} · {saved} saved" if saved > 1 else ""
        sid = extract_account_snowflake(self.state.token)
        uid = f" · ID {sid}" if sid and self.account_name != f"ID {sid}" else ""
        return f"Account: {T.COLOR_PRIMARY}{self.account_name or 'unknown'}{T.COLOR_TEXT}{uid}{more}"

    def _show_orb_advice(self) -> int | None:
        T = self.terminal
        props = self._account_props()
        try:
            balance = int(self._discord_get(ORB_BALANCE_URL, props)["balance"])
        except Exception as exc:
            T.log(f"{T.COLOR_MUTED}Could not read your orb balance ({exc}).{T.COLOR_RESET}")
            return None
        thrown = None
        try:
            for _, _, value in badge_progress(self._fetch_badges(props), (ORB_VOID_BADGE_ID,)):
                if value is not None:
                    thrown = int(value)
        except Exception:
            pass
        frames = orb_void_bar(balance, thrown or 0, max(10, min(32, shutil.get_terminal_size((120, 30)).columns - 45)))
        head = f"  {T._render_timestamp()} {T.COLOR_MUTED}·{T.COLOR_RESET} "
        stats, *advice = orb_void_advice(balance, thrown or 0)
        T.log(orb_void_paint(stats, T.COLOR_TEXT, T.COLOR_PRIMARY) + T.COLOR_RESET)
        if sys.stdout.isatty():
            for frame in frames:
                print(f"\r{head}{frame}", end="", flush=True)
                time.sleep(min(0.04, 1.0 / len(frames)))
            print()
        else:
            print(head + frames[-1])
        for line in advice:
            T.log(orb_void_paint(line, T.COLOR_TEXT, T.COLOR_PRIMARY) + T.COLOR_RESET)
        if thrown is None:
            T.log(f"{T.COLOR_MUTED}Orbs thrown earlier could not be read, so this assumes none.{T.COLOR_RESET}")
        print()
        return balance

    def throw_orbs_into_void(self) -> None:
        from datetime import datetime, timezone
        T = self.terminal
        T.display_header()
        T.warning("Orb Void", "Orbs spent here cannot be recovered.")
        T.log(self._account_summary())
        if not self.state.token:
            T.failure("Orb Void", "No active account token found.")
            input(f"\n  {T.COLOR_PRIMARY}›{T.COLOR_RESET} Press enter to return")
            return
        balance = self._show_orb_advice()
        while True:
            try:
                raw = input(f"  {T.COLOR_MUTED}Amount of orbs to throw (number, all, or blank to cancel):{T.COLOR_RESET} ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                return
            if not raw:
                return
            if raw.lower() == "all":
                if balance is not None and balance > 0:
                    amount = balance
                    break
                T.failure("Orb Void", "You have no orbs to throw." if balance == 0 else "Your balance could not be read, enter a number.")
                continue
            if raw.isascii() and raw.isdigit() and int(raw) > 0:
                amount = int(raw)
                if balance is not None and amount > balance:
                    T.failure("Orb Void", f"You only have {balance:,} Orbs.")
                    continue
                break
            T.failure("Orb Void", "Enter a positive whole number.")
        print()
        if arrow_menu(f"Throw {amount:,} orbs into the Void?", ["Cancel", "Yes, send"]) != 1:
            T.log("Cancelled.")
            input(f"\n  {T.COLOR_PRIMARY}›{T.COLOR_RESET} Press enter to return")
            return
        print()
        payload = {
            "sink_id": ORB_VOID_SINK_ID,
            "quantity": amount,
            "batch_timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        }
        headers = {
            "accept": "*/*",
            "accept-language": CLIENT_LOCALE,
            "authorization": self.state.token,
            "content-type": "application/json",
            **({"cookie": self.state.cookie} if self.state.cookie else {}),
            "origin": "https://discord.com",
            "referer": "https://discord.com/channels/@me",
            "user-agent": USER_AGENT_IDENTIFIER,
            "x-debug-options": "bugReporterEnabled",
            "x-discord-locale": CLIENT_LOCALE,
            "x-discord-timezone": CLIENT_TIMEZONE,
            "x-super-properties": (lambda v: v if isinstance(v, str) else base64.b64encode(json.dumps(v).encode("utf-8")).decode("utf-8"))(self._account_props()),
        }
        req = urllib.request.Request(
            ORB_VOID_URL,
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers=headers,
        )
        status, body_text = 0, ""
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                status = resp.status
                body_text = resp.read().decode("utf-8", errors="replace")
        except urllib.error.HTTPError as exc:
            status = exc.code
            body_text = exc.read().decode("utf-8", errors="replace")
        except Exception as exc:
            T.failure("Orb Void", f"Request failed: {exc}")
            T.log(f"{T.COLOR_MUTED}The orbs may have been sent anyway, check your balance before you try again.{T.COLOR_RESET}")
            input(f"\n  {T.COLOR_PRIMARY}›{T.COLOR_RESET} Press enter to return")
            return
        detail = ""
        retry_after = None
        try:
            parsed = json.loads(body_text) if body_text else {}
            if isinstance(parsed, dict):
                detail = str(parsed.get("message") or "").strip()
                retry_after = parsed.get("retry_after")
        except ValueError:
            detail = body_text.strip()[:200]
        if 200 <= status < 300:
            T.success("Orb Void", f"Sent {amount:,} orbs to the Void.")
        elif status in (403, 404):
            msg = f"{ORB_VOID_ROLLOUT_NOTE} (HTTP {status}{f': {detail}' if detail else ''})"
            T.failure("Orb Void", msg)
        elif status == 400:
            msg = f"HTTP {status}{f' ({detail})' if detail else ''} — ORB_VOID_SINK_ID may have changed or expired."
            T.failure("Orb Void", msg)
        elif status == 429:
            wait = f" Try again in {retry_after}s." if retry_after else ""
            T.failure("Orb Void", f"HTTP 429 rate limited.{wait}")
        else:
            T.failure("Orb Void", f"HTTP {status}{f' ({detail})' if detail else ''}")
        input(f"\n  {T.COLOR_PRIMARY}›{T.COLOR_RESET} Press enter to return")

    def render_main_menu(self) -> None:
        T = self.terminal
        options = [
            "Level up all",
            GAME_TIME_MENU,
            "Game Variety",
            "Streaming",
            "Start Watcher",
            ORB_VOID_MENU,
            INSPECT_MENU,
            SWITCH_ACCOUNT_MENU,
            ADD_ACCOUNT_MENU,
            CREDENTIALS_MENU,
            FINGERPRINT_MENU,
            EXIT_MENU,
        ]
        while True:
            T.display_header()
            T.log(self._account_summary())
            T.log(f"Detectable Titles: {T.COLOR_PRIMARY}{len(self.catalog)}{T.COLOR_TEXT}")
            T.log(f"Cumulative Logged: {T.COLOR_PRIMARY}{self.state.total_games_claimed}{T.COLOR_TEXT} titles · {T.COLOR_PRIMARY}{self.state.total_hours_claimed:,.1f}h{T.COLOR_TEXT} playtime")
            stream_hours, stream_sessions = self._streamer_totals()
            T.log(f"Total Stream Hours: {T.COLOR_PRIMARY}{stream_hours:,.1f}h{T.COLOR_TEXT} ({stream_sessions} sessions)")
            print()

            choice = arrow_menu("Select what badge to level", options)
            print()
            picked = None if choice is None else options[choice]
            if picked is None or picked == EXIT_MENU:
                BANNER.crt_shutdown()
                break
            if choice == 0:
                self.level_up_all()
            elif choice == 1:
                self.game_time_menu()
            elif choice == 2:
                self.trigger_playtime_ingestion(None, VARIETY_DEFAULT_HOURS, "Game Variety")
            elif choice == 3:
                self.trigger_streaming()
            elif choice == 4:
                self.start_watcher()
            elif picked == ORB_VOID_MENU:
                self.throw_orbs_into_void()
            elif picked == INSPECT_MENU:
                self.inspect_profile()
            elif picked == SWITCH_ACCOUNT_MENU:
                self.switch_account()
            elif picked == ADD_ACCOUNT_MENU:
                self.add_account()
            elif picked == CREDENTIALS_MENU:
                self._reconfigure_credentials()
            elif picked == FINGERPRINT_MENU:
                self.configure_executable_fingerprint()


def struct_size_is_32() -> bool:
    import struct
    return struct.calcsize("P") == 4


def execute_entrypoint() -> None:
    if os.name != "nt":
        for sig in (signal.SIGHUP, signal.SIGTERM):
            signal.signal(sig, lambda signum, frame: sys.exit(128 + signum))
    try:
        ApplicationController().start()
    except KeyboardInterrupt:
        BANNER.crt_shutdown()
        TerminalInterface().warning("exit", "Execution halted by user.", delay=0.03)
    except EOFError:
        if sys.stdin.isatty():
            BANNER.crt_shutdown()
            TerminalInterface().warning("exit", "Execution halted by user.", delay=0.03)
            return
        print()
        TerminalInterface().warning("exit", "No interactive terminal (stdin closed). Run Notorious maxer from a terminal window.")
        sys.exit(1)


if __name__ == "__main__":
    execute_entrypoint()
