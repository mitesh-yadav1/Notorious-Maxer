# lib/secret_store.py
from __future__ import annotations

import ast
import base64
import codecs
import hashlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

DPAPI_TAG = "dpapi1:"
KEYRING_TAG = "keyring:"
SERVICE = "notorious_maxer"

_warned: dict[str, str] = {}
_restricted: set[str] = set()
# Keyring items are per install folder, so two copies never share a token.
_SCOPE = hashlib.sha256(str(Path(__file__).resolve().parent.parent).encode("utf-8")).hexdigest()[:12]


def _item(name: str, slot: str = "") -> str:
    return f"{name}@{_SCOPE}/{slot}" if slot else f"{name}@{_SCOPE}"


def _warn(key: str, message: str) -> None:
    if key not in _warned:
        _warned[key] = message
        print(f"  secret store: {message}", file=sys.stderr)


def _dpapi(encrypt: bool, data: bytes, name: str) -> bytes | None:
    import ctypes
    from ctypes import wintypes

    class Blob(ctypes.Structure):
        _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]

    def make(raw: bytes):
        buf = ctypes.create_string_buffer(raw, len(raw))
        return Blob(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char))), buf

    crypt32, kernel32 = ctypes.windll.crypt32, ctypes.windll.kernel32
    kernel32.LocalFree.argtypes = [ctypes.c_void_p]
    kernel32.LocalFree.restype = ctypes.c_void_p
    blob_p = ctypes.POINTER(Blob)
    if encrypt:
        crypt32.CryptProtectData.argtypes = [blob_p, wintypes.LPCWSTR, blob_p, ctypes.c_void_p,
                                             ctypes.c_void_p, wintypes.DWORD, blob_p]
        crypt32.CryptProtectData.restype = wintypes.BOOL
        fn, first = crypt32.CryptProtectData, "Notorious maxer"
    else:
        crypt32.CryptUnprotectData.argtypes = [blob_p, ctypes.c_void_p, blob_p, ctypes.c_void_p,
                                               ctypes.c_void_p, wintypes.DWORD, blob_p]
        crypt32.CryptUnprotectData.restype = wintypes.BOOL
        fn, first = crypt32.CryptUnprotectData, None

    data_in, keep_data = make(data)
    entropy, keep_entropy = make(b"NotoriousMaxer:" + name.encode("utf-8"))
    data_out = Blob()
    ok = fn(ctypes.byref(data_in), first, ctypes.byref(entropy), None, None, 0x1, ctypes.byref(data_out))
    del keep_data, keep_entropy
    if not ok:
        return None
    try:
        return ctypes.string_at(data_out.pbData, data_out.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(data_out.pbData, ctypes.c_void_p))


def _keyring_tool_present() -> bool:
    return os.name != "nt" and shutil.which("secret-tool") is not None


def _secret_tool(args: list[str], data: bytes | None = None) -> bytes | None:
    try:
        done = subprocess.run(["secret-tool", *args], input=data, capture_output=True, timeout=15)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout if done.returncode == 0 else None


def available() -> bool:
    return os.name == "nt" or _keyring_tool_present()


def is_protected(stored: str) -> bool:
    return stored.startswith((DPAPI_TAG, KEYRING_TAG))


def protect(name: str, value: str, slot: str = "") -> str:
    if not value:
        return ""
    if os.name == "nt":
        try:
            blob = _dpapi(True, value.encode("utf-8"), name)
        except Exception:
            blob = None
        if blob:
            return DPAPI_TAG + base64.b64encode(blob).decode("ascii")
        _warn("dpapi", "Windows DPAPI failed, secrets are stored in plaintext.")
        return value
    if _keyring_tool_present():
        item = _item(name, slot)
        done = _secret_tool(["store", "--label", f"Notorious maxer {name}", "service", SERVICE, "name", item],
                            value.encode("utf-8"))
        if done is not None:
            return KEYRING_TAG + item
        _warn("keyring", "could not reach the desktop keyring (locked or no session), "
                         "secrets are stored in plaintext with mode 0600.")
        return value
    if sys.platform in ("darwin", "android") or os.environ.get("ANDROID_ROOT") or os.environ.get("TERMUX_VERSION"):
        _warn("nostore", "no keyring Notorious maxer can use on this system, secrets are stored in plaintext with mode 0600.")
    else:
        _warn("nostore", "install libsecret's secret-tool to keep secrets in the desktop keyring, "
                         "until then they are stored in plaintext with mode 0600.")
    return value


def reveal(name: str, stored: str) -> str:
    if not stored:
        return ""
    if stored.startswith(DPAPI_TAG):
        if os.name != "nt":
            return ""
        try:
            raw = _dpapi(False, base64.b64decode(stored[len(DPAPI_TAG):]), name)
        except Exception:
            return ""
        return raw.decode("utf-8", "replace") if raw else ""
    if stored.startswith(KEYRING_TAG):
        out = _secret_tool(["lookup", "service", SERVICE, "name", stored[len(KEYRING_TAG):]])
        if out is None:
            _warn("keyring-read", "could not read from the desktop keyring (locked, no session or secret-tool missing). "
                                  "Saved secrets stay there and are used again once the keyring can be reached.")
            return ""
        return out.decode("utf-8", "replace")
    return stored


def discard(name: str, slot: str = "") -> bool:
    if not _keyring_tool_present():
        return True
    attrs = ["service", SERVICE, "name", _item(name, slot)]
    if _secret_tool(["clear", *attrs]) is not None:
        return True
    # clear also fails when nothing matched; search still lists locked items
    return _secret_tool(["search", *attrs]) == b""


def read_clipboard() -> str | None:
    """First line of the clipboard text, "" when it is empty, None when no clipboard tool works."""
    if os.name == "nt":
        # a cold PowerShell start can take several seconds
        tries = [(["powershell", "-NoProfile", "-Command", "Get-Clipboard"], 10)]
    elif sys.platform == "darwin":
        tries = [(["pbpaste"], 3)]
    else:
        tries = [(["wl-paste", "-n"], 3), (["xclip", "-o", "-selection", "clipboard"], 3), (["xsel", "-b", "-o"], 3),
                 (["gdbus", "call", "--session", "--dest", "org.kde.klipper", "--object-path", "/klipper",
                   "--method", "org.kde.klipper.klipper.getClipboardContents"], 3),
                 (["termux-clipboard-get"], 3)]
    for cmd, timeout in tries:
        if not shutil.which(cmd[0]):
            continue
        try:
            out = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore",
                                 timeout=timeout, stdin=subprocess.DEVNULL)
        except Exception:
            continue
        if out.returncode != 0:
            continue
        text = out.stdout
        if cmd[0] == "gdbus":
            try:
                text = ast.literal_eval(text.strip())[0]
            except (ValueError, SyntaxError, IndexError, TypeError):
                continue
        first = (text.splitlines() or [""])[0]
        return "".join(c for c in first if c.isprintable()).strip()
    return None


def masked_input(prompt: str) -> str:
    """Like input(), but echoes one * per character so a token never shows on screen."""
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return input(prompt)
    room = max(1, shutil.get_terminal_size((80, 24)).columns - len(re.sub(r"\x1b\[[0-9;]*m", "", prompt)) - 1)
    chars: list[str] = []
    hinted = False
    sys.stdout.write(prompt)
    sys.stdout.flush()

    def feed(text: str) -> bool:
        nonlocal hinted
        for ch in re.sub(r"\x1b(\[[0-9;?]*[ -/]*[@-~]|O.)?", "", text):
            if ch in ("\r", "\n"):
                return True
            if ch == "\x03":
                raise KeyboardInterrupt
            if ch in ("\x08", "\x7f"):
                if chars:
                    if len(chars) <= room:
                        sys.stdout.write("\b \b")
                    chars.pop()
            elif ch == "\x15":
                sys.stdout.write("\b \b" * min(len(chars), room))
                chars.clear()
            elif ch == "\x16":
                clip = read_clipboard()
                if clip:
                    feed(clip)
                elif clip is None and not hinted:
                    hinted = True
                    sys.stdout.write("\r\nCould not read the clipboard, paste with Ctrl+Shift+V or a right click.\r\n"
                                     + prompt + "*" * min(len(chars), room))
            elif ch.isprintable():
                chars.append(ch)
                if len(chars) <= room:
                    sys.stdout.write("*")
        sys.stdout.flush()
        return False

    try:
        if os.name == "nt":
            import msvcrt
            while True:
                ch = msvcrt.getwch()
                if ch in ("\x00", "\xe0"):
                    msvcrt.getwch()
                elif feed(ch):
                    break
        else:
            import termios
            fd = sys.stdin.fileno()
            old = termios.tcgetattr(fd)
            mode = termios.tcgetattr(fd)
            mode[3] &= ~(termios.ECHO | termios.ICANON)
            mode[6][termios.VMIN], mode[6][termios.VTIME] = 1, 0
            decoder = codecs.getincrementaldecoder("utf-8")("ignore")
            termios.tcsetattr(fd, termios.TCSADRAIN, mode)
            try:
                while True:
                    data = os.read(fd, 4096)
                    if not data or feed(decoder.decode(data)):
                        break
            finally:
                termios.tcsetattr(fd, termios.TCSADRAIN, old)
    finally:
        sys.stdout.write("\n")
        sys.stdout.flush()
    return "".join(chars)


def restrict_file(path: str | os.PathLike, force: bool = False) -> None:
    if os.name != "nt":
        return
    target = Path(path)
    key = str(target.resolve())
    if key in _restricted and target.exists() and not force:
        return
    _restricted.add(key)
    user = os.environ.get("USERNAME", "")
    if not user:
        _warn("acl", "could not read the Windows user name, file permissions were not tightened.")
        return
    domain = os.environ.get("USERDOMAIN", "")
    who = f"{domain}\\{user}" if domain else user
    try:
        target.touch(exist_ok=True)
        done = subprocess.run(["icacls", str(target), "/inheritance:r", "/grant:r", f"{who}:F"],
                              capture_output=True, timeout=15)
        failed = done.returncode != 0
    except (OSError, subprocess.SubprocessError):
        failed = True
    if failed:
        _warn("acl", f"could not tighten permissions on {target.name}.")


if __name__ == "__main__":
    token = protect("selftest", "abc.123_secret")
    assert reveal("selftest", token) == "abc.123_secret", "round trip failed"
    assert reveal("selftest", "legacy-plain") == "legacy-plain", "legacy value must pass through"
    assert protect("selftest", "") == "" and reveal("selftest", "") == ""
    discard("selftest")
    print("ok:", "protected" if is_protected(token) else "plaintext fallback (no store available)")
