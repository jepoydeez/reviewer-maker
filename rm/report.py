"""Builds the troubleshooting report. It stays on this computer until the user sends it to someone."""
import json, os, platform, sqlite3, sys, tempfile, time, zipfile
from importlib import metadata
from pathlib import Path
from . import ai, cloud, online, reader, updates

PARTS = ("flask", "requests", "pypdfium2", "pillow", "numpy", "onnxruntime", "onnxruntime-directml", "rapidocr", "pywebview", "keyring")


def downloads():
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
                p = Path(os.path.expandvars(winreg.QueryValueEx(k, "{374DE290-123F-4565-9164-39C4925E467B}")[0]))
                if p.is_dir():
                    return p
        except OSError:
            pass
    p = Path.home() / "Downloads"
    return p if p.is_dir() else Path.home()


def version(name):
    try:
        return metadata.version(name)
    except metadata.PackageNotFoundError:
        return None


def build(db, hw, app_version, folder=None):
    """Writes the zip and returns its path. Your AI keys are kept in Windows, not in these files, and are removed if one turns up anyway."""
    keys = [k.strip() for who in (*cloud.ALL, online.NAME) if (k := cloud.get_key(who) or "").strip()]
    keys += [online.owner_key(k) for k in keys[-1:] if cloud.get_key(online.NAME)]
    home = str(Path.home())

    def clean(text):
        for k in keys:
            text = text.replace(k, "[key removed]")
        for h in {home, home.replace("\\", "/"), home.replace("\\", "\\\\")}:
            text = text.replace(h, "%USERPROFILE%")
        return text
    info = {"app": app_version, "made": time.strftime("%Y-%m-%d %H:%M"), "windows": platform.platform(), "python": sys.version,
            "hardware": hw, "ollama": ai.ollama_version(), "models": ai.ollama_models(), "settings": db.settings(),
            "scan_reader": {"device": reader.ocr.device, "last_problem": reader.ocr.why, "card_ready": reader.ocr.card_ready(), "workers": reader.ocr.workers},
            "parts": {p: version(p) for p in PARTS}, "saved_keys": [who for who in cloud.ALL if cloud.get_key(who)], "installed": updates.FROZEN}
    out = Path(folder or downloads()) / time.strftime("Reviewer Maker report %Y-%m-%d %H%M%S.zip")
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        copy = Path(tmp) / "reviewer.db"
        db.copy_to(copy)
        con = sqlite3.connect(copy)
        con.execute("VACUUM")                                    # text that was deleted stays inside the file until this
        con.close()
        if any(k.encode() in copy.read_bytes() for k in keys):
            raise ValueError("One of your AI keys is written inside a deck. Remove it from that card or page, then export again.")
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(copy, "reviewer.db")
            z.writestr("computer.json", clean(json.dumps(info, indent=2, ensure_ascii=False)))
            for name in ("errors.log", "startup-error.txt"):
                f = db.dir / name
                if f.exists():
                    z.writestr(name, clean(f.read_text(encoding="utf-8", errors="replace")))
    return out
