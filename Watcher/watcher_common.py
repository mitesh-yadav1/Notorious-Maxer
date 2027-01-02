# Watcher/watcher_common.py
"""
watcher_common.py

Shared pieces for the Notorious maxer stream watcher: dependency check,
constants, redacted debug log, token storage, async helpers, and local
gateway client properties. No third-party endpoints or profile mutations.
"""

import asyncio
import base64
import json
import os
import platform
import sys
import threading
import time

try:
    import truststore
    truststore.inject_into_ssl()
except Exception:
    pass

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))
try:
    import secret_store
except ImportError:
    sys.exit("lib/secret_store.py is missing next to NotoriousMaxer.py (one folder up).")

missing = []
try:
    import websockets
except ImportError:
    missing.append("websockets")
try:
    import davey
    if not hasattr(davey.DaveSession, "prepare_transition"):
        missing.append('"davey>=0.2.0"')
except ImportError:
    missing.append("davey")
if missing:
    pip = "py -3 -m pip" if os.name == "nt" else f'"{sys.executable}" -m pip'
    print(f"Missing dependency. Run: {pip} install " + " ".join(missing))
    try:
        input("Press Enter to exit...")
    except EOFError:
        pass
    sys.exit(1)

GATEWAY_URL = "wss://gateway.discord.gg/?v=9&encoding=json"
ORIGIN = "https://discord.com"
LOCATE_WAIT_SECONDS = 15
STEP_TIMEOUT = 15
STREAM_JOIN_DELAY = 5
TEARDOWN_PAUSE = 1.5
STABLE_SECONDS = 60
GATEWAY_OFFLINE_LIMIT = 20 * 60
DEFAULT_MAX_ATTEMPTS = 8
MAX_SESSION_SECONDS = 9.5 * 3600

CAPABILITIES = 16381
CLIENT_BUILD_NUMBER = 594031
CLIENT_PROPERTIES = {
    "os": "Windows",
    "browser": "Chrome",
    "device": "",
    "system_locale": "en-US",
    "browser_user_agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
    ),
    "browser_version": "124.0.0.0",
    "os_version": "10",
    "referrer": "",
    "referring_domain": "",
    "release_channel": "stable",
    "client_build_number": CLIENT_BUILD_NUMBER,
    "client_event_source": None,
}

GATEWAY_CLOSE_CODES = {
    4004: "authentication failed (bad or expired token)",
    4003: "not authenticated",
    4002: "payload not understood",
    4005: "already authenticated",
    4007: "invalid sequence",
    4008: "rate limited",
    4009: "session timed out",
    4010: "invalid shard",
    4011: "sharding required",
    4012: "invalid API version",
    4013: "invalid intents",
    4014: "disallowed intents",
}
FATAL_GATEWAY_CODES = {4004, 4010, 4011, 4012, 4013, 4014}

VOICE_CLOSE_CODES = {
    4001: "unknown opcode",
    4002: "failed to decode payload",
    4003: "not authenticated",
    4004: "authentication failed",
    4005: "already authenticated",
    4006: "session no longer valid",
    4009: "session timeout",
    4011: "server not found",
    4012: "unknown protocol",
    4014: "disconnected",
    4015: "voice server crashed",
    4016: "unknown encryption mode",
    4017: "end-to-end encryption (DAVE) required",
    4020: "bad request",
    4021: "rate limited",
    4022: "call terminated",
}

MODES = ("aead_xchacha20_poly1305_rtpsize", "aead_aes256_gcm_rtpsize")
SECRET_KEYS = {"token", "secret_key"}
LOGGED_EVENTS = {"RESUMED", "VOICE_STATE_UPDATE", "VOICE_SERVER_UPDATE", "STREAM_CREATE", "STREAM_SERVER_UPDATE", "STREAM_DELETE"}


class DebugLog:
    """Writes a redacted trace to a file. Secrets never reach the file."""

    def __init__(self):
        self.fh = None
        self.path = None
        self.secrets = set()

    def open(self, path):
        self.path = os.path.abspath(path)
        try:
            fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            self.fh = os.fdopen(fd, "w", encoding="utf-8")
            if os.name != "nt":
                os.fchmod(fd, 0o600)
        except OSError:
            self.fh = None
        self.write("env", f"python {platform.python_version()} on {platform.platform()}, "
                          f"websockets {getattr(websockets, '__version__', '?')}, "
                          f"davey {getattr(davey, '__version__', '?')}")

    def add_secret(self, value):
        if value and len(str(value)) > 6:
            self.secrets.add(str(value))

    def clean_text(self, text):
        for secret in self.secrets:
            text = text.replace(secret, "<redacted>")
        return text

    def redact(self, obj):
        if isinstance(obj, dict):
            out = {}
            for key, value in obj.items():
                if key in SECRET_KEYS:
                    self.add_secret(value if isinstance(value, str) else None)
                    out[key] = "<redacted>"
                else:
                    out[key] = self.redact(value)
            return out
        if isinstance(obj, list):
            return [self.redact(v) for v in obj]
        return obj

    def write(self, kind, text):
        if not self.fh:
            return
        try:
            self.fh.write(f"{time.strftime('%H:%M:%S')} {kind:<8} {self.clean_text(text)}\n")
            self.fh.flush()
        except (OSError, ValueError):
            pass

    def frame(self, kind, direction, obj):
        try:
            text = json.dumps(self.redact(obj), separators=(",", ":"))
        except (TypeError, ValueError):
            text = repr(obj)
        if len(text) > 1500:
            text = text[:1500] + "...(cut)"
        self.write(kind, f"{direction} {text}")


DBG = DebugLog()


def _colors_on():
    if os.environ.get("NO_COLOR") or not getattr(sys.stdout, "isatty", lambda: False)():
        return False
    if os.name == "nt":
        try:
            import ctypes
            kernel = ctypes.windll.kernel32
            handle = kernel.GetStdHandle(-11)
            mode = ctypes.c_ulong()
            if not kernel.GetConsoleMode(handle, ctypes.byref(mode)):
                return False
            if not kernel.SetConsoleMode(handle, mode.value | 0x0004):
                return False
        except Exception:
            return False
    return True


COLOR = _colors_on()
_CODES = {"red": "31", "green": "32", "yellow": "33", "blue": "34", "magenta": "35", "cyan": "36",
          "gray": "90", "bold": "1", "bgreen": "1;32", "byellow": "1;33", "bred": "1;31"}


def paint(text, color):
    if not COLOR or not color:
        return str(text)
    return f"\033[{_CODES[color]}m{text}\033[0m"


LOG_INDENT = 0


def log(msg, color=None, shown=None):
    text = shown if shown is not None else paint(msg, color)
    try:
        print(f"{paint('[' + time.strftime('%H:%M:%S') + ']', 'gray')} {' ' * LOG_INDENT}{text}", flush=True)
    except OSError:
        pass
    DBG.write("log", msg)


def rule(title="", width=56):
    line = (f"-- {title} " if title else "")
    line = (line + "-" * width)[:width]
    try:
        print(paint("  " + line, "gray"), flush=True)
    except OSError:
        pass


def header(title, subtitle=""):
    try:
        print()
        print("  " + paint(title, "bold") + (paint("  " + subtitle, "gray") if subtitle else ""), flush=True)
    except OSError:
        pass
    rule()


class section:
    def __init__(self, title):
        self.title = title

    def __enter__(self):
        global LOG_INDENT
        rule(self.title)
        LOG_INDENT += 2
        return self

    def __exit__(self, *exc):
        global LOG_INDENT
        LOG_INDENT = max(0, LOG_INDENT - 2)
        rule()
        return False


def close_code(exc):
    return getattr(getattr(exc, "rcvd", None), "code", None) or getattr(exc, "code", None)


def ask_digits(prompt):
    while True:
        raw = input(prompt).strip()
        if raw.isdigit():
            return raw
        print("Enter a numeric ID.")


_INPUT_THREADS = []


def async_input(prompt):
    """input() in a daemon thread so Ctrl+C is never blocked by it."""
    loop = asyncio.get_running_loop()
    fut = loop.create_future()

    def deliver(setter, value):
        def apply():
            if not fut.done():
                setter(value)
        try:
            loop.call_soon_threadsafe(apply)
        except RuntimeError:
            pass

    def worker():
        try:
            value = input(prompt)
        except BaseException as exc:
            deliver(fut.set_exception, exc)
            return
        deliver(fut.set_result, value)

    fut.add_done_callback(lambda f: f.cancelled() or f.exception())
    thread = threading.Thread(target=worker, daemon=True)
    _INPUT_THREADS.append(thread)
    thread.start()
    return fut


def exit_pause():
    """'Press Enter to exit...' that cannot collide with an unanswered async_input prompt."""
    pending = [t for t in _INPUT_THREADS if t.is_alive()]
    try:
        if pending:
            print("Press Enter to exit...", flush=True)
            for thread in pending:
                thread.join()
        else:
            input("Press Enter to exit...")
    except (EOFError, KeyboardInterrupt, OSError):
        pass


TOKEN_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "watcher_session.json")


def load_saved_token():
    try:
        with open(TOKEN_PATH, encoding="utf-8") as fh:
            stored = str(json.load(fh).get("token", "")).strip()
    except (OSError, ValueError, AttributeError):
        return ""
    token = secret_store.reveal("watcher_token", stored).strip()
    if token and not secret_store.is_protected(stored) and secret_store.available():
        save_token(token)
    return token


def save_token(token):
    payload = {"token": secret_store.protect("watcher_token", token)}
    try:
        if os.name == "nt":
            secret_store.restrict_file(TOKEN_PATH)
            with open(TOKEN_PATH, "w", encoding="utf-8") as fh:
                json.dump(payload, fh, indent=2)
        else:
            fd = os.open(TOKEN_PATH, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                os.fchmod(fh.fileno(), 0o600)
                json.dump(payload, fh, indent=2)
    except OSError as exc:
        print(f"Could not save the token ({exc}).")
        return
    try:
        os.chmod(TOKEN_PATH, 0o600)
    except OSError:
        pass


def forget_token():
    secret_store.discard("watcher_token")
    try:
        os.remove(TOKEN_PATH)
    except OSError:
        pass


def token_user_id(token):
    """Account id encoded in the first part of a user token, or "" if it cannot be read."""
    try:
        prefix = token.split(".", 1)[0]
        return base64.b64decode(prefix + "=" * (-len(prefix) % 4)).decode("utf-8")
    except Exception:
        return ""


def env_token():
    return os.environ.get("DISCORD_ALT_TOKEN", "").strip().strip('"').strip("'")


def get_token(fresh=False):
    """The ALT account token (the account that watches). fresh=True skips env and saved file."""
    token = "" if fresh else env_token()
    save = False
    if not token and not fresh:
        token = load_saved_token()
        if token:
            print("Alt account token loaded from watcher_session.json.")
    if not token:
        print("The alt account token is saved to watcher_session.json.")
        for _ in range(3):
            try:
                token = secret_store.masked_input("Alt account token: ").strip().strip('"').strip("'")
            except (EOFError, KeyboardInterrupt):
                print()
                sys.exit("No token provided.")
            if not token or (" " not in token and len(token) >= 30):
                break
            print("That does not look like a user token (too short or contains spaces), paste it again.")
        else:
            sys.exit("No usable token entered.")
        save = True
    token = token.strip('"').strip("'")
    if not token:
        sys.exit("No token provided.")
    if " " in token or len(token) < 30:
        print("That does not look like a user token (too short or contains spaces).")
    if save:
        save_token(token)
    return token


def load_client_properties():
    """Local client properties for gateway identify (zero third-party requests)."""
    return dict(CLIENT_PROPERTIES), "local"


async def wait_any(events, timeout):
    tasks = [asyncio.create_task(e.wait()) for e in events]
    try:
        await asyncio.wait(tasks, timeout=timeout, return_when=asyncio.FIRST_COMPLETED)
    finally:
        for t in tasks:
            t.cancel()
    return [e for e in events if e.is_set()]


async def wait_all(events, timeout):
    deadline = time.time() + timeout
    for e in events:
        remaining = deadline - time.time()
        if remaining <= 0:
            return False
        try:
            await asyncio.wait_for(e.wait(), remaining)
        except asyncio.TimeoutError:
            return False
    return True
