#!/usr/bin/env python3
# GameTime/StandIns.py
from __future__ import annotations

import atexit
import glob
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import random
from pathlib import Path
from typing import Any, Callable, Protocol, Sequence

WORKSPACE_DIR = Path(__file__).resolve().parent.parent
LIB_DIR = WORKSPACE_DIR / "lib"

TerminalInterface = Any


class DetectableTitle(Protocol):
    title_id: str
    display_name: str
    binary_name: str


is_safe_binary_name: Callable[[object], bool] | None = None
is_native_termux: Callable[[], bool] | None = None
arrow_menu: Callable[..., int | None] | None = None
menu_capacity: Callable[[], int] | None = None
BACK_TO_MENU: float | None = None
MAX_GAME_HOURS: float | None = None
GAME_TIME_MENU: str | None = None


def setup(host: Any) -> None:
    global is_safe_binary_name, is_native_termux, arrow_menu, menu_capacity
    global BACK_TO_MENU, MAX_GAME_HOURS, GAME_TIME_MENU
    is_safe_binary_name = host.is_safe_binary_name
    is_native_termux = host.is_native_termux
    arrow_menu = host.arrow_menu
    menu_capacity = host.menu_capacity
    BACK_TO_MENU = host.BACK_TO_MENU
    MAX_GAME_HOURS = host.MAX_GAME_HOURS
    GAME_TIME_MENU = host.GAME_TIME_MENU


TIME_DEFAULT_GAMES = 3
TIME_DEFAULT_HOURS = 10.0
MIN_GAME_MINUTES = 10
MIN_GAME_HOURS = MIN_GAME_MINUTES / 60
GAME_TIME_LEVELS = (
    (1, "Dabbler", 1.0),
    (2, "Regular", 3.0),
    (3, "Grinder", 10.0),
    (4, "No-Lifer", 24.0),
)


def _stub_work_base() -> str | None:
    for base in (LIB_DIR / "stubs", Path.home() / "Downloads"):
        try:
            base.mkdir(parents=True, exist_ok=True)
            return str(base)
        except Exception:
            continue
    return None


STUB_PREFIX = "notorious_stub_"
GAME_TIME_STUB_SOURCE = r'''using System;
using System.Drawing;
using System.Windows.Forms;
static class P {
  static Icon MakeStarIcon() {
    var bmp = new Bitmap(32, 32);
    using (var g = Graphics.FromImage(bmp)) {
      g.Clear(Color.Transparent);
      g.SmoothingMode = System.Drawing.Drawing2D.SmoothingMode.AntiAlias;
      PointF c = new PointF(16f, 16f);
      float outerR = 15f, innerR = 6f;
      PointF[] pts = new PointF[10];
      for (int i = 0; i < 10; i++) {
        double angle = Math.PI / 2 * 3 + i * Math.PI / 5;
        float r = (i % 2 == 0) ? outerR : innerR;
        pts[i] = new PointF(c.X + (float)(r * Math.Cos(angle)), c.Y + (float)(r * Math.Sin(angle)));
      }
      using (var brush = new SolidBrush(Color.Gold))
        g.FillPolygon(brush, pts);
    }
    return Icon.FromHandle(bmp.GetHicon());
  }
  [STAThread] static void Main(string[] a) {
    Application.EnableVisualStyles();
    Form f = new Form();
    f.Text = System.IO.Path.GetFileNameWithoutExtension(Application.ExecutablePath);
    f.Icon = MakeStarIcon();
    f.ClientSize = new Size(320, 90);
    f.StartPosition = FormStartPosition.CenterScreen;
    f.WindowState = FormWindowState.Minimized;
    Label l = new Label(); l.Text = "Running"; l.Dock = DockStyle.Fill;
    l.TextAlign = ContentAlignment.MiddleCenter; f.Controls.Add(l);
    Application.Run(f);
  }
}
'''
OWN_STUB_NAME = f"{STUB_PREFIX}{hashlib.sha256(GAME_TIME_STUB_SOURCE.encode('utf-8')).hexdigest()[:10]}.exe"


def _find_csc() -> str | None:
    windir = os.environ.get("SystemRoot", r"C:\Windows")
    for fw in ("Framework64", "Framework"):
        path = os.path.join(windir, "Microsoft.NET", fw, "v4.0.30319", "csc.exe")
        if os.path.exists(path):
            return path
    return None


def _drop_old_stubs(keep: Path) -> None:
    for old in LIB_DIR.glob(STUB_PREFIX + "*.exe"):
        if old != keep:
            try:
                old.unlink()
            except OSError:
                pass


def ensure_own_stub() -> Path | None:
    if os.name != "nt":
        return None
    out = LIB_DIR / OWN_STUB_NAME
    if out.exists() and out.stat().st_size > 0:
        return out
    csc = _find_csc()
    if not csc:
        return None
    src = LIB_DIR / "notorious_stub.cs"
    try:
        LIB_DIR.mkdir(parents=True, exist_ok=True)
        src.write_text(GAME_TIME_STUB_SOURCE, encoding="utf-8")
        cmd = [csc, "/nologo", "/optimize+", "/target:winexe",
               "/r:System.Windows.Forms.dll", "/r:System.Drawing.dll", f"/out:{out}", str(src)]
        res = subprocess.run(
            cmd, capture_output=True, text=True, timeout=90,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if res.returncode != 0 or not out.exists():
            return None
        _drop_old_stubs(out)
        return out
    except Exception:
        return None
    finally:
        try:
            src.unlink()
        except Exception:
            pass


def _stub_candidates(show_window: bool = True) -> list[tuple[str, list[str], bool]]:
    out: list[tuple[str, list[str], bool]] = []
    if show_window:
        own = ensure_own_stub()
        if own:
            out.append((str(own), [], False))
    if os.name == "nt":
        sys32 = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32")
        for exe, args, pipe in (
            ("ping.exe", ["-t", "127.0.0.1"], False),
            ("findstr.exe", ["x"], True),
            ("sort.exe", [], True),
            ("find.exe", ["x"], True),
        ):
            path = os.path.join(sys32, exe)
            if os.path.exists(path):
                out.append((path, args, pipe))
    else:
        sleep = shutil.which("sleep")
        if sleep:
            out.append((sleep, ["2147483647"], False))
    out.append((sys.executable, ["-c", "import time; time.sleep(10**9)"], False))
    return out


STAND_IN_JOB: Any = None


def _end_with_us(proc: subprocess.Popen) -> None:
    global STAND_IN_JOB
    if os.name != "nt":
        return
    try:
        import ctypes
        from ctypes import wintypes

        class Basic(ctypes.Structure):
            _fields_ = [("user_time", ctypes.c_int64), ("job_time", ctypes.c_int64), ("flags", wintypes.DWORD),
                        ("min_ws", ctypes.c_size_t), ("max_ws", ctypes.c_size_t), ("procs", wintypes.DWORD),
                        ("affinity", ctypes.c_size_t), ("priority", wintypes.DWORD), ("scheduling", ctypes.DWORD)]

        class Extended(ctypes.Structure):
            _fields_ = [("basic", Basic), ("io", ctypes.c_uint64 * 6), ("proc_mem", ctypes.c_size_t),
                        ("job_mem", ctypes.c_size_t), ("peak_proc_mem", ctypes.c_size_t), ("peak_job_mem", ctypes.c_size_t)]

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateJobObjectW.restype = wintypes.HANDLE
        if STAND_IN_JOB is None:
            info = Extended()
            info.basic.flags = 0x2000
            job = kernel.CreateJobObjectW(None, None)
            if not job:
                return
            if not kernel.SetInformationJobObject(wintypes.HANDLE(job), 9, ctypes.byref(info), ctypes.sizeof(info)):
                kernel.CloseHandle(wintypes.HANDLE(job))
                return
            STAND_IN_JOB = job
        kernel.AssignProcessToJobObject(wintypes.HANDLE(STAND_IN_JOB), wintypes.HANDLE(int(proc._handle)))
    except Exception:
        pass


class FakeGame:

    def __init__(self, name: str, exe: str, show_window: bool = True) -> None:
        self.name = name
        self.exe = exe
        self.show_window = show_window
        self.root: Path | None = None
        self.proc: subprocess.Popen | None = None
        self.path = ""
        self.stub = ""

    def start(self) -> None:
        if not is_safe_binary_name(self.exe):
            raise RuntimeError(f"unsafe executable name {self.exe!r}")
        errors: list[str] = []
        for stub, args, pipe in _stub_candidates(self.show_window):
            self.root = Path(tempfile.mkdtemp(prefix="nm_", dir=_stub_work_base()))
            target = self.root / self.exe
            try:
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(stub, target)
                if os.path.basename(stub).startswith(STUB_PREFIX):
                    with open(target, "ab") as fh:
                        fh.write(os.urandom(random.randint(256, 4096)))
                if os.name != "nt":
                    target.chmod(0o755)
                flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
                si: subprocess.STARTUPINFO | None = None
                if os.name == "nt" and not self.show_window:
                    si = subprocess.STARTUPINFO()
                    si.dwFlags = subprocess.STARTF_USESHOWWINDOW
                    si.wShowWindow = 0
                self.proc = subprocess.Popen(
                    [str(target), *args],
                    cwd=str(target.parent),
                    stdin=subprocess.PIPE if pipe else subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=flags,
                    startupinfo=si,
                )
                _end_with_us(self.proc)
                time.sleep(1.0)
                if self.proc.poll() is None:
                    self.path = str(target)
                    self.stub = os.path.basename(stub)
                    return
                errors.append(f"{os.path.basename(stub)} exited with code {self.proc.returncode}")
            except Exception as exc:
                errors.append(f"{os.path.basename(stub)}: {exc}")
            self.stop()
        raise RuntimeError("; ".join(errors) or "no stand-in binary available")

    def alive(self) -> bool:
        return self.proc is not None and self.proc.poll() is None

    def stop(self) -> None:
        if self.proc is not None:
            try:
                if self.proc.stdin:
                    self.proc.stdin.close()
            except Exception:
                pass
            try:
                self.proc.terminate()
                try:
                    self.proc.wait(timeout=3)
                except subprocess.TimeoutExpired:
                    self.proc.kill()
                    self.proc.wait(timeout=3)
            except Exception:
                pass
            self.proc = None
        if self.root is not None:
            for _ in range(10):
                try:
                    shutil.rmtree(self.root)
                    break
                except Exception:
                    time.sleep(0.3)
            else:
                shutil.rmtree(self.root, ignore_errors=True)
            self.root = None


ACTIVE_STAND_INS: list[FakeGame] = []
ACTIVE_STAND_INS_LOCK = threading.Lock()


def _cleanup_stand_ins() -> None:
    with ACTIVE_STAND_INS_LOCK:
        items = list(ACTIVE_STAND_INS)
        ACTIVE_STAND_INS.clear()
    for item in items:
        item.stop()


atexit.register(_cleanup_stand_ins)


STUBS_DIR_LOCK: Any = None


def _lock_stubs_dir(exclusive: bool) -> bool:
    global STUBS_DIR_LOCK
    if os.name == "nt":
        return True
    import fcntl
    try:
        if STUBS_DIR_LOCK is None:
            (LIB_DIR / "stubs").mkdir(parents=True, exist_ok=True)
            STUBS_DIR_LOCK = open(LIB_DIR / "stubs" / ".lock", "a")
        fcntl.flock(STUBS_DIR_LOCK, (fcntl.LOCK_EX | fcntl.LOCK_NB) if exclusive else fcntl.LOCK_SH)
        return True
    except BlockingIOError:
        return False
    except OSError:
        return True


def _purge_stale_stubs() -> None:
    if _lock_stubs_dir(exclusive=True):
        with ACTIVE_STAND_INS_LOCK:
            live = {str(f.root) for f in ACTIVE_STAND_INS if f.root is not None}
        for folder in (LIB_DIR / "stubs").glob("nm_*"):
            if str(folder) not in live:
                shutil.rmtree(folder, ignore_errors=True)
    _lock_stubs_dir(exclusive=False)


DISCORD_START_TIMEOUT = 120.0


def is_android() -> bool:
    return is_native_termux() or os.path.isdir("/data/data/com.termux")


ANDROID_NO_GAME_TIME = "Stand-ins need the Discord desktop app on this device, on a phone use the Endpoint run"
DISCORD_SETTLE_SECONDS = 8.0
DISCORD_PROCESS_NAMES = ("discord.exe", "discordptb.exe", "discordcanary.exe", "discorddevelopment.exe")
DISCORD_PGREP_PATTERN = "discord|discordptb|discordcanary|discord-ptb|discord-canary|discord ptb|discord canary|discord-phoenix"


def discord_running() -> bool:
    try:
        if os.name == "nt":
            out = subprocess.run(
                ["tasklist", "/FO", "CSV", "/NH"], capture_output=True, text=True, errors="ignore", timeout=20,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ).stdout.lower()
            return any(f'"{name}"' in out for name in DISCORD_PROCESS_NAMES)
        uid = str(os.geteuid())
        if subprocess.run(["pgrep", "-u", uid, "-ix", DISCORD_PGREP_PATTERN], capture_output=True, timeout=10).returncode == 0:
            return True
        return subprocess.run(["pgrep", "-u", uid, "-f", r"discord(-ptb|-canary)?/(resources/)?app\.asar"],
                              capture_output=True, timeout=10).returncode == 0
    except Exception:
        return False


def discord_can_see_games(T: TerminalInterface, client: str = "Discord") -> bool:
    if os.name == "nt" or not os.path.isdir("/proc"):
        return True
    match = ["-ix", DISCORD_PGREP_PATTERN] if client == "Discord" else ["-if", client.lower()]
    try:
        pids = subprocess.run(["pgrep", *match], capture_output=True, text=True, timeout=10).stdout.split()
    except Exception:
        return True
    kinds = set()
    for pid in pids:
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as fh:
                exe = fh.read().decode("utf-8", "ignore")
            with open(f"/proc/{pid}/cgroup", encoding="utf-8", errors="ignore") as fh:
                cgroup = fh.read()
            with open(f"/proc/{pid}/status", encoding="utf-8", errors="ignore") as fh:
                uid = next(int(line.split()[1]) for line in fh if line.startswith("Uid:"))
        except (OSError, ValueError, StopIteration):
            continue
        if exe.startswith("/app/") or "app-flatpak-" in cgroup:
            kinds.add("flatpak")
        elif uid != os.geteuid():
            kinds.add("user")
        elif exe.startswith("/snap/") or "snap.discord" in cgroup:
            kinds.add("snap")
        else:
            kinds.add("native")
    if not kinds or "native" in kinds:
        return True
    if "snap" in kinds:
        T.warning("discord", "Snap Discord only sees games after: snap connect discord:system-observe")
        return True
    if "user" in kinds:
        T.failure("discord", f"{client} runs as another user, it only sees games of its own user, start Notorious maxer without sudo")
    else:
        T.failure("discord", f"Flatpak {client} cannot see other programs, so it never detects games, use the .deb/.rpm/.tar.gz app")
    return False


OTHER_DISCORD_CLIENTS = ("Vesktop", "Equibop", "Legcord", "ArmCord", "WebCord")


def other_discord_client() -> str:
    if os.name == "nt":
        return ""
    for name in OTHER_DISCORD_CLIENTS:
        try:
            if subprocess.run(["pgrep", "-u", str(os.geteuid()), "-if", name.lower()], capture_output=True, timeout=10).returncode == 0:
                return name
        except Exception:
            return ""
    return ""


def any_client_running() -> bool:
    return discord_running() or bool(other_discord_client())


def other_client_ready(T: TerminalInterface, name: str) -> bool:
    if not discord_can_see_games(T, name):
        return False
    if not discord_ipc_ready():
        T.failure("discord", f"{name} is open but its Rich Presence is off, turn on arRPC (Rich Presence) in {name}'s settings, it detects the games")
        return False
    T.success("discord", f"{name} is open, it detects the games through its Rich Presence")
    return True


def discord_ipc_ready() -> bool:
    try:
        if os.name == "nt":
            try:
                if any(n.lower().startswith("discord-ipc-") for n in os.listdir("\\\\.\\pipe\\")):
                    return True
            except OSError:
                pass
            return any(os.path.exists(f"\\\\.\\pipe\\discord-ipc-{i}") for i in range(10))
        runtimes = [os.environ.get("XDG_RUNTIME_DIR"), os.environ.get("TMPDIR"), "/tmp"]
        tmpdir = os.environ.get("TMPDIR")
        if sys.platform == "darwin" and tmpdir:
            runtimes.append(os.path.dirname(tmpdir.rstrip("/")))
        found = [os.path.normpath(path) for runtime in dict.fromkeys(r for r in runtimes if r) for parts in (
            ("discord-ipc-*",), ("snap.discord", "discord-ipc-*"),
            ("app", "com.discordapp.Discord", "discord-ipc-*"), ("app", "com.discordapp.DiscordCanary", "discord-ipc-*"),
        ) for path in glob.glob(os.path.join(runtime, *parts))]
        listening = _listening_unix_sockets()
        if listening is None:
            return bool(found)
        return any(path in listening for path in found)
    except Exception:
        return False


def _listening_unix_sockets() -> set[str] | None:
    try:
        with open("/proc/net/unix", encoding="utf-8", errors="replace") as fh:
            rows = fh.read().splitlines()[1:]
    except OSError:
        return None
    paths = set()
    for row in rows:
        cols = row.split(None, 7)
        if len(cols) == 8 and int(cols[3], 16) & 0x10000:
            paths.add(os.path.normpath(cols[7]))
    return paths


DISCORD_VARIANTS = (
    ("discord", "Discord", ("discord", "Discord")),
    ("discordptb", "Discord PTB", ("discord-ptb", "DiscordPTB")),
    ("discordcanary", "Discord Canary", ("discord-canary", "DiscordCanary")),
)


def _discord_variants_by_last_use() -> list[tuple[str, str, tuple[str, ...]]]:
    if sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config")

    def last_use(variant: tuple[str, str, tuple[str, ...]]) -> float:
        try:
            return (base / variant[0]).stat().st_mtime
        except OSError:
            return 0.0

    return sorted(DISCORD_VARIANTS, key=last_use, reverse=True)


def launch_discord(use_link: bool = True) -> bool:
    quiet = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL}
    try:
        if os.name == "nt":
            local = os.environ.get("LOCALAPPDATA")
            detached = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            if local:
                for folder, exe in (("Discord", "Discord.exe"), ("DiscordPTB", "DiscordPTB.exe"),
                                    ("DiscordCanary", "DiscordCanary.exe")):
                    updater = Path(local) / folder / "Update.exe"
                    if updater.exists():
                        subprocess.Popen([str(updater), "--processStart", exe], creationflags=detached, close_fds=True, **quiet)
                        return True
            os.startfile("discord://")
            return True
        variants = _discord_variants_by_last_use()
        if sys.platform == "darwin" and shutil.which("open"):
            for _, app, _ in variants:
                if subprocess.run(["open", "-a", app], timeout=20, **quiet).returncode == 0:
                    return True
        for _, _, names in variants:
            for name in names:
                path = shutil.which(name)
                if path:
                    subprocess.Popen([path], start_new_session=True, **quiet)
                    return True
        opener = shutil.which("xdg-open")
        if opener and use_link:
            subprocess.Popen([opener, "discord://"], start_new_session=True, **quiet)
            return True
    except Exception:
        pass
    return False


def ensure_discord_ready(T: TerminalInterface) -> bool:
    if is_android():
        T.failure("discord", ANDROID_NO_GAME_TIME)
        return False
    if discord_running():
        if not discord_can_see_games(T):
            return False
        T.success("discord", "app is open")
        return True
    if os.name != "nt" and os.geteuid() == 0:
        T.failure("discord", "Notorious maxer runs as root (sudo), Discord only sees games of its own user, start it without sudo")
        return False
    other = other_discord_client()
    if other:
        return other_client_ready(T, other)
    T.warning("discord", "app is not open, starting it")
    if not launch_discord():
        T.warning("discord", "could not find the app to start, open Discord yourself, waiting for it")
    start = time.time()
    try:
        while not discord_running():
            other = other_discord_client()
            if other:
                return other_client_ready(T, other)
            if time.time() - start > DISCORD_START_TIMEOUT:
                T.failure("discord", f"Discord did not start within {DISCORD_START_TIMEOUT:g}s")
                return False
            time.sleep(1.0)
        if not discord_can_see_games(T):
            return False
        T.log("Discord started, waiting for it to finish loading")
        last = time.time()
        while not discord_ipc_ready():
            waited = time.time() - start
            if waited > DISCORD_START_TIMEOUT:
                T.warning("discord", "it never reported ready, continuing anyway")
                break
            if time.time() - last >= 10:
                T.log(f"{T.COLOR_MUTED}still loading... {waited:.0f}s{T.COLOR_RESET}")
                last = time.time()
            time.sleep(1.0)
        time.sleep(DISCORD_SETTLE_SECONDS)
    except KeyboardInterrupt:
        T.warning("discord", "cancelled")
        return False
    T.success("discord", "app is ready")
    return True


def folder_variant(title: DetectableTitle) -> str | None:
    folder = "".join(c for c in title.display_name if c not in '<>:"/\\|?*').strip().rstrip(".")
    base = title.binary_name.split("/")[-1]
    if not folder or not base:
        return None
    cand = f"{folder}/{base}"
    return cand if cand.lower() != title.binary_name.lower() else None


class GameTime:
    def __init__(self, app: Any) -> None:
        if arrow_menu is None:
            raise RuntimeError("GameTime.setup(host) must be called before GameTime(app)")
        self.app = app

    @property
    def terminal(self) -> TerminalInterface:
        return self.app.terminal

    @property
    def state(self) -> Any:
        return self.app.state

    @property
    def catalog(self) -> list[DetectableTitle]:
        return self.app.catalog

    def _pause(self, *args: Any, **kwargs: Any) -> Any:
        return self.app._pause(*args, **kwargs)

    def _ensure_runtime_readiness(self) -> bool:
        return self.app._ensure_runtime_readiness()

    def _ask_hours(self, *args: Any, **kwargs: Any) -> Any:
        return self.app._ask_hours(*args, **kwargs)

    def _pick_number(self, *args: Any, **kwargs: Any) -> Any:
        return self.app._pick_number(*args, **kwargs)

    def _ask_claim_params(self, *args: Any, **kwargs: Any) -> Any:
        return self.app._ask_claim_params(*args, **kwargs)

    def _filter_title_selection(self, *args: Any, **kwargs: Any) -> list[DetectableTitle]:
        return self.app._filter_title_selection(*args, **kwargs)

    def _select_games_for_time(self) -> list[DetectableTitle] | None:
        T = self.terminal
        chosen: list[DetectableTitle] = []
        chosen_ids: set[str] = set()
        term = ""
        while True:
            pool = [g for g in self.catalog if g.title_id not in chosen_ids]
            if term:
                needle = term.lower()
                pool = [g for g in pool if needle in g.display_name.lower()]
            pool = pool[: max(1, menu_capacity() - 3)]

            options = [g.display_name for g in pool]
            search_idx = len(options)
            options.append(f"Search by name... (last: {term})" if term else "Search by name...")
            done_idx = None
            if chosen:
                done_idx = len(options)
                options.append(f"Done ({len(chosen)} selected)")
            back_idx = len(options)
            options.append("Back")

            heading = "Pick games for Game Time"
            if chosen:
                heading += f" · {len(chosen)} picked"
            idx = arrow_menu(heading, options)
            if idx is None or idx == back_idx:
                return None
            if done_idx is not None and idx == done_idx:
                return chosen
            if idx == search_idx:
                term = input(f"  {T.COLOR_MUTED}search:{T.COLOR_RESET} ").strip()
                continue
            pick = pool[idx]
            chosen.append(pick)
            chosen_ids.add(pick.title_id)
            T.success("added", pick.display_name)
            term = ""

    def _pick_game_time_level(self, label: str = "What level?") -> float | None:
        T = self.terminal
        presets = [hours for _, _, hours in GAME_TIME_LEVELS]
        names = {hours: name for _, name, hours in GAME_TIME_LEVELS}
        tiers = {hours: tier for tier, _, hours in GAME_TIME_LEVELS}

        def custom() -> float | None:
            value = self._ask_hours(f"Custom hours (max {MAX_GAME_HOURS:g})", TIME_DEFAULT_HOURS)
            if value is not None and value > MAX_GAME_HOURS:
                T.failure("input", f"Hours is capped at {MAX_GAME_HOURS:g}.")
                return None
            return value

        return self._pick_number(
            label, presets,
            lambda v: f"Level {tiers[v]} · {names[v]} ({v:g}h per game)", presets[0], custom,
        )

    def _pick_game_time_plan(self, titles: Sequence[DetectableTitle]):
        T = self.terminal
        idx = arrow_menu("How much time per game?", [
            "Same time for every game",
            "Different time for each game",
            "Back",
        ])
        if idx is None or idx == 2:
            return BACK_TO_MENU
        if idx == 0:
            return self._pick_game_time_level()
        plan: dict[str, float] = {}
        for n, title in enumerate(titles, 1):
            T.log(f"{T.COLOR_PRIMARY}[{n}/{len(titles)}]{T.COLOR_RESET} {title.display_name}")
            hours = self._pick_game_time_level(f"Time for {title.display_name}?")
            if hours == BACK_TO_MENU:
                return BACK_TO_MENU
            if hours is None:
                return None
            plan[title.title_id] = hours
        return plan

    def _launch_real_stand_in(self, name: str, exe: str, show_window: bool = True) -> FakeGame | None:
        T = self.terminal
        fake = FakeGame(name, exe, show_window)
        with ACTIVE_STAND_INS_LOCK:
            ACTIVE_STAND_INS.append(fake)
        try:
            fake.start()
        except Exception as exc:
            with ACTIVE_STAND_INS_LOCK:
                ACTIVE_STAND_INS.remove(fake)
            T.failure("game time", f"{name}: {exc}")
            return None
        T.success("started", f"{name} via {fake.stub} pid={fake.proc.pid if fake.proc else '?'}")
        return fake

    def run_real_game_time(self, titles: Sequence[DetectableTitle], hours: float | dict[str, float]) -> list[DetectableTitle]:
        T = self.terminal
        T.display_header()
        too_short: set[float] = set()

        def hours_for(title: DetectableTitle) -> float:
            value = hours.get(title.title_id, TIME_DEFAULT_HOURS) if isinstance(hours, dict) else hours
            if value > MAX_GAME_HOURS:
                T.warning("cap", f"{title.display_name}: {value:g}h exceeds the {MAX_GAME_HOURS:g}h limit, using {MAX_GAME_HOURS:g}h.")
                value = MAX_GAME_HOURS
            if value < MIN_GAME_HOURS:
                if value not in too_short:
                    too_short.add(value)
                    T.warning("pace", f"{value:g}h per game is under {MIN_GAME_MINUTES} min, using {MIN_GAME_MINUTES} min "
                                      f"(at most {60 // MIN_GAME_MINUTES} game starts an hour).")
                value = MIN_GAME_HOURS
            return value

        plan: list[tuple[DetectableTitle, float]] = []
        seen_exes: set[str] = set()
        for title in titles:
            exe_key = title.binary_name.lower()
            if exe_key in seen_exes:
                T.warning("skip", f"{title.display_name} uses {title.binary_name}, already queued for another pick")
                continue
            seen_exes.add(exe_key)
            plan.append((title, hours_for(title)))

        total_hours = sum(h for _, h in plan)
        mode = "same time for each" if not isinstance(hours, dict) else "custom time per game"
        T.log(f"{T.COLOR_PRIMARY}Game Time{T.COLOR_RESET} · {len(plan)} title(s) one by one · {total_hours:,.1f}h total ({mode})")
        T.separator()
        if not plan:
            T.failure("game time", "no titles to run")
            self._pause()
            return []

        if not ensure_discord_ready(T):
            self._pause()
            return []

        _purge_stale_stubs()
        launched_titles: list[DetectableTitle] = []
        hours_done = 0.0
        credited = 0
        stopped = False
        next_start = 0.0
        exits_in_row = 0
        try:
            for number, (title, game_hours) in enumerate(plan, 1):
                if stopped:
                    break
                wait = next_start - time.monotonic()
                if wait > 0:
                    T.log(f"next game in {wait / 60:.0f} min (at most {60 // MIN_GAME_MINUTES} game starts an hour, Ctrl+C to stop)")
                    try:
                        time.sleep(wait)
                    except KeyboardInterrupt:
                        T.warning("game time", "stopped early")
                        stopped = True
                        break
                T.log(f"{T.COLOR_PRIMARY}[{number}/{len(plan)}]{T.COLOR_RESET} {title.display_name} · {game_hours:g}h")
                running: list[FakeGame] = []
                try:
                    fake = self._launch_real_stand_in(title.display_name, title.binary_name)
                    if fake:
                        running.append(fake)
                        alt_exe = folder_variant(title)
                        if alt_exe:
                            alt = self._launch_real_stand_in(title.display_name, alt_exe, show_window=False)
                            if alt:
                                running.append(alt)
                except KeyboardInterrupt:
                    _cleanup_stand_ins()
                    T.warning("game time", "stopped early")
                    stopped = True
                    break
                if not running:
                    continue
                launched_titles.append(title)
                next_start = time.monotonic() + MIN_GAME_MINUTES * 60

                target = game_hours * 3600
                played = gone = 0.0
                exited = False
                last = time.monotonic()
                try:
                    while played < target:
                        left = target - played
                        alive = sum(f.alive() for f in running)
                        T.log(f"{title.display_name}: {alive}/{len(running)} process(es) alive · {left / 3600:,.2f}h left · game {number}/{len(plan)} (Ctrl+C to stop)")
                        nap = min(30.0, max(1.0, left))
                        time.sleep(nap)
                        now = time.monotonic()
                        step, last = min(now - last, nap + 60.0), now
                        if not any(f.alive() for f in running):
                            T.warning("game time", f"{title.display_name}: stand-in process exited, moving on")
                            exited = True
                            break
                        if not any_client_running():
                            gone += step
                            if gone > DISCORD_START_TIMEOUT:
                                T.warning("discord", "app was closed, stopping Game Time")
                                stopped = True
                                break
                            continue
                        gone = 0.0
                        played += step
                except KeyboardInterrupt:
                    T.warning("game time", "stopped early")
                    stopped = True
                finally:
                    for f in running:
                        f.stop()
                        with ACTIVE_STAND_INS_LOCK:
                            if f in ACTIVE_STAND_INS:
                                ACTIVE_STAND_INS.remove(f)
                ran = min(game_hours, played / 3600)
                hours_done += ran
                credited += ran > 0
                exits_in_row = exits_in_row + 1 if exited else 0
                if exits_in_row >= 3:
                    T.failure("game time", "the stand-ins keep exiting on their own (antivirus?), stopping Game Time")
                    stopped = True
                if not stopped:
                    T.success("done", f"{title.display_name} ran for {round(ran, 2):g}h")
        except KeyboardInterrupt:
            _cleanup_stand_ins()
            T.warning("game time", "stopped early")
            stopped = True

        if not launched_titles:
            if not stopped:
                T.failure("game time", "No stand-in process could be started for any selected title.")
            self._pause()
            return []

        T.success("completed", f"{credited} title(s) ran one by one for about {hours_done:,.1f}h total")
        self.state.total_games_claimed += credited
        self.state.total_hours_claimed += hours_done
        self.state.persist()
        T.log(f"{T.COLOR_MUTED}note: discord badge progression updates every 24-48h on analytics sync.{T.COLOR_RESET}")
        self._pause()
        return launched_titles

    def trigger_quick_game_time(self, default_games: int, default_hours: float) -> None:
        T = self.terminal
        T.display_header()
        params = self._ask_claim_params("Game Time", default_games, default_hours)
        if params == BACK_TO_MENU:
            return
        if not params:
            self._pause()
            return
        count, hours = params
        titles = self._filter_title_selection(count, shuffle=True)
        if not titles:
            T.failure("catalog", "No titles selected.")
            self._pause()
            return
        started = self.run_real_game_time(titles, hours)
        picked = {title.title_id for title in titles}
        started_ids = {title.title_id for title in started}
        self.state.used_games = [gid for gid in self.state.used_games if gid not in picked or gid in started_ids]
        self.state.persist()

    def game_time_menu(self) -> None:
        if is_android():
            self.terminal.failure("discord", ANDROID_NO_GAME_TIME)
            self._pause("go back")
            return
        self._game_time_desktop_menu()

    def _game_time_desktop_menu(self) -> None:
        T = self.terminal
        if not self._ensure_runtime_readiness():
            self._pause()
            return
        while True:
            T.display_header()
            idx = arrow_menu(GAME_TIME_MENU, [
                "Pick games & level",
                "Quick (random games, same hours each, one by one)",
                "Back to Main menu",
            ])
            if idx is None or idx == 2:
                return
            if idx == 0:
                titles = self._select_games_for_time()
                if titles is None:
                    continue
                hours = self._pick_game_time_plan(titles)
                if hours == BACK_TO_MENU or hours is None:
                    continue
                self.run_real_game_time(titles, hours)
                return
            if idx == 1:
                self.trigger_quick_game_time(TIME_DEFAULT_GAMES, TIME_DEFAULT_HOURS)
                return
