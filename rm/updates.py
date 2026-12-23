"""Looks for a newer app, a newer model list and newer versions of the models on this computer. It only asks; nothing is installed or
downloaded until you press the button. A check sends no information about you: it fetches public files from GitHub and Ollama."""
import hashlib, json, os, re, subprocess, sys, time
from pathlib import Path
import requests
from .ai import AIError

REPO = "jepoydeez/reviewer-maker"
API = os.environ.get("REVIEWER_GITHUB_API", "https://api.github.com")
RAW = os.environ.get("REVIEWER_GITHUB_RAW", "https://raw.githubusercontent.com")
REGISTRY = os.environ.get("REVIEWER_REGISTRY", "https://registry.ollama.ai")
DOWNLOADS = os.environ.get("REVIEWER_GITHUB_FILES", f"https://github.com/{REPO}/releases/download/")
PAGE = f"https://github.com/{REPO}/releases"
FROZEN = bool(getattr(sys, "frozen", False))
TAG = re.compile(r"[\w.\-]+(?:/[\w.\-]+)?:[\w.\-]+")
MAX_APP = 700 * 2**20


def numbers(v):
    return tuple(int(x) for x in re.findall(r"\d+", str(v))[:4])


def newer(a, b):
    a, b = numbers(a), numbers(b)
    n = max(len(a), len(b))
    return a + (0,) * (n - len(a)) > b + (0,) * (n - len(b))


def _get(url, **kw):
    try:
        return requests.get(url, timeout=kw.pop("timeout", 15), **kw)
    except requests.RequestException:
        raise AIError("Could not reach the internet to look for updates.")


# ---------- the app itself ----------
def latest():
    """The newest published version: {"version", "notes", "url", "size", "sha256", "page"}, or None if there is none to install."""
    r = _get(f"{API}/repos/{REPO}/releases/latest", headers={"Accept": "application/vnd.github+json"})
    if r.status_code == 404:
        return None
    if r.status_code != 200:
        raise AIError("GitHub didn't answer the update check. The app will try again later.")
    d = r.json()
    a = next((a for a in d.get("assets", []) if re.fullmatch(r"ReviewerMakerSetup-[\d.]+\.exe", a.get("name", ""))), None)
    sha = str((a or {}).get("digest") or "")
    if not a or not re.fullmatch(r"sha256:[0-9a-f]{64}", sha) or not a["browser_download_url"].startswith(DOWNLOADS):
        return None
    return {"version": ".".join(map(str, numbers(d["tag_name"]))), "notes": str(d.get("body") or "")[:4000], "url": a["browser_download_url"], "size": int(a.get("size") or 0),
            "sha256": sha[7:], "page": PAGE}


def download(info, folder, progress, cancelled):
    """Fetches the installer and checks that it is exactly the published file. Returns its path, or None if stopped."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*"):
        old.unlink(missing_ok=True)
    part, out = folder / "download.part", folder / f"ReviewerMakerSetup-{info['version']}.exe"
    h, got = hashlib.sha256(), 0
    try:
        with requests.get(info["url"], stream=True, timeout=(15, 120)) as r, open(part, "wb") as f:
            if r.status_code != 200:
                raise AIError("The new version could not be downloaded. Try again later.")
            for b in r.iter_content(2**18):
                if cancelled():
                    break
                got += len(b)
                if got > MAX_APP:
                    raise AIError("The download is larger than expected, so it was stopped.")
                f.write(b); h.update(b)
                progress(got, info["size"] or got)
    except requests.RequestException:
        part.unlink(missing_ok=True)
        raise AIError("The download was interrupted. Try again.")
    if cancelled():
        part.unlink(missing_ok=True)
        return None
    if h.hexdigest() != info["sha256"]:
        part.unlink(missing_ok=True)
        raise AIError("The downloaded file isn't the one that was published, so it was deleted. Try again later.")
    part.replace(out)
    return out


def install(path):
    """Starts the installer. It waits for the app to close, replaces it and opens it again."""
    subprocess.Popen([str(path), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/REOPEN=1"], close_fds=True,
                     creationflags=(subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP) if sys.platform == "win32" else 0)


# ---------- the list of models ----------
def good_list(cat):
    """Is this a model list the app can use? It comes from the internet, so every field is checked."""
    num = lambda x: isinstance(x, (int, float)) and not isinstance(x, bool) and 0 < x < 10**5
    text = lambda x, n: isinstance(x, str) and 0 < len(x) <= n
    return (isinstance(cat, dict) and re.fullmatch(r"\d{4}-\d\d-\d\d", str(cat.get("updated"))) and text(cat.get("note"), 600) and isinstance(cat.get("models"), list) and 0 < len(cat["models"]) <= 40
            and all(isinstance(m, dict) and TAG.fullmatch(str(m.get("tag"))) and text(m.get("name"), 80) and all(num(m.get(k)) for k in ("rank", "size_gb", "text_gb", "kv_mb", "ram_gb")) for m in cat["models"])
            and all(isinstance(m, dict) and TAG.fullmatch(str(m.get("tag"))) and text(m.get("name"), 80) for m in cat.get("others", []))
            and all(k in ("openai", "claude", "gemini") and isinstance(v, list) and all(text(x, 80) for x in v) for k, v in cat.get("cloud", {}).items()))


def fetch_list(folder):
    """Saves the newest model list if it is a good one."""
    r = _get(f"{RAW}/{REPO}/main/rm/models.json")
    if r.status_code != 200 or len(r.content) > 200_000:
        return
    try:
        cat = r.json()
    except ValueError:
        return
    if good_list(cat):
        (Path(folder) / "models.json").write_text(json.dumps(cat), encoding="utf-8")


# ---------- models ----------
def published(tag):
    """(digest, download size in GB, size of the part that writes in GB) of a model as Ollama publishes it now, or None if there is no such model."""
    if not TAG.fullmatch(tag):
        return None
    name, _, v = tag.partition(":")
    r = _get(f"{REGISTRY}/v2/{name if '/' in name else 'library/' + name}/manifests/{v}", headers={"Accept": "application/vnd.docker.distribution.manifest.v2+json"})
    if r.status_code != 200:
        return None
    try:
        layers = r.json()["layers"]
    except (ValueError, KeyError, TypeError):
        return None
    part = lambda kind: sum(l.get("size", 0) for l in layers if l.get("mediaType", "").endswith(kind))
    return hashlib.sha256(r.content).hexdigest(), round(sum(l.get("size", 0) for l in layers) / 1e9, 1), round(part("image.model") / 1e9, 1)


def check(db, version, installed, using, advice):
    """Everything in one go. Returns what was found, which is also kept in the settings. A part that can't be reached is left out."""
    old = db.settings()["updates"]
    out, problems = {"at": time.time(), "app": None, "models": {}, "suggest": None}, []
    try:
        new = latest()
        out["app"] = new if new and newer(new["version"], version) else None
    except AIError as e:
        problems.append(str(e)); out["app"] = old.get("app")
        if out["app"] and not newer(out["app"]["version"], version):
            out["app"] = None
    try:
        fetch_list(db.dir)
    except AIError as e:
        problems.append(str(e))
    for m in installed:
        if m["tag"] == using and m.get("digest"):
            try:
                p = published(m["tag"])
                if p and p[0] != m["digest"]:
                    out["models"][m["tag"]] = {"digest": p[0], "size_gb": p[1]}
            except AIError as e:
                problems.append(str(e))
    out["suggest"] = advice()
    out["problem"] = problems[0] if problems else ""
    db.set(updates=out)
    return out
