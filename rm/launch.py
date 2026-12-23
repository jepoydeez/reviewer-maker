"""Starts other programs. The installed app carries its own copies of some Windows parts, and a program it starts must not pick those up."""
import os, subprocess, sys

FROZEN = bool(getattr(sys, "frozen", False))


def start(cmd, **kw):
    if not (FROZEN and sys.platform == "win32"):
        return subprocess.Popen(cmd, **kw)
    import ctypes
    k = ctypes.windll.kernel32
    kw["env"] = {**(kw.get("env") or os.environ), "PYINSTALLER_RESET_ENVIRONMENT": "1"}
    k.SetDllDirectoryW(None)
    try:
        return subprocess.Popen(cmd, **kw)
    finally:
        k.SetDllDirectoryW(sys._MEIPASS)
