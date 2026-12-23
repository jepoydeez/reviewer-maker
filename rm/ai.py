"""Talks to Ollama, which runs the AI on this computer. The cloud AIs are in cloud.py."""
import atexit, base64, json, os, shutil, socket, subprocess, sys, time
from pathlib import Path
import requests
from . import gpu, launch

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0
OLLAMA = os.environ.get("REVIEWER_OLLAMA", "http://127.0.0.1:11434")
_started = None


class AIError(Exception):
    """fatal=True stops the whole job; otherwise only this request failed."""
    def __init__(self, msg, fatal=False):
        super().__init__(msg)
        self.fatal = fatal


# ---------- Ollama ----------
def ollama_exe():
    p = shutil.which("ollama")
    if not p and sys.platform == "win32":
        q = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Ollama" / "ollama.exe"
        p = str(q) if q.exists() else None
    return p


def ollama_version():
    try:
        return requests.get(OLLAMA + "/api/version", timeout=2).json().get("version", "?")
    except (requests.RequestException, ValueError):
        return None


def ollama_start():
    global _started
    if ollama_version():
        return True
    exe = ollama_exe()
    if not exe:
        return False
    _started = launch.start([exe, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW)
    atexit.register(_started.terminate)
    for _ in range(40):
        if ollama_version():
            return True
        time.sleep(0.5)
    return False


KEPT = "reviewer-maker-previous/"        # the name an old version is kept under while its update is tried


def ollama_models():
    try:
        r = requests.get(OLLAMA + "/api/tags", timeout=5).json()
        return [{"tag": m["name"], "size_gb": round(m.get("size", 0) / 1e9, 1), "digest": m.get("digest", "").removeprefix("sha256:")}
                for m in r.get("models", []) if not m["name"].startswith(KEPT)]
    except (requests.RequestException, ValueError):
        return []


def ollama_kept():
    """Models whose update was cut off, for example because the computer was turned off: {tag: the name its old version is kept under}."""
    try:
        r = requests.get(OLLAMA + "/api/tags", timeout=5).json()
        return {m["name"].removeprefix(KEPT): m["name"] for m in r.get("models", []) if m["name"].startswith(KEPT)}
    except (requests.RequestException, ValueError):
        return {}


def ollama_pull(tag, progress, cancelled):
    try:
        with requests.post(OLLAMA + "/api/pull", json={"model": tag, "stream": True}, stream=True, timeout=(10, 300)) as r:
            if r.status_code != 200:
                raise AIError(pull_error(tag, r.text), True)
            parts = {}
            for line in r.iter_lines():
                if cancelled():
                    return False
                if not line:
                    continue
                d = json.loads(line)
                if d.get("error"):
                    raise AIError(pull_error(tag, d["error"]), True)
                if d.get("digest") and d.get("total"):
                    parts[d["digest"]] = (d.get("completed", 0), d["total"])
                    progress(sum(a for a, _ in parts.values()), sum(b for _, b in parts.values()), "")
                else:
                    progress(None, None, d.get("status", ""))
                if d.get("status") == "success":
                    return True
    except requests.RequestException:
        raise AIError("The download was interrupted. Press Download again to continue from where it stopped.", True)
    raise AIError("The download stopped early. Press Download again to continue.", True)


def pull_error(tag, text):
    if "newer version of ollama" in text.lower():
        return f"{tag} needs a newer Ollama. Press Update Ollama in Settings, then download the model again."
    if "not exist" in text.lower() or "not found" in text.lower():
        return f"Ollama has no model called {tag}. Check the name on ollama.com/library."
    return f"Ollama could not download {tag}: {text[:200]}"


def ollama_copy(tag, to):
    """A second name for a model. It takes no extra space until one of the two changes."""
    r = requests.post(OLLAMA + "/api/copy", json={"source": tag, "destination": to}, timeout=30)
    if r.status_code != 200:
        raise AIError("Ollama could not keep a copy of the current model, so nothing was changed.", True)


def ollama_delete(tag):
    requests.delete(OLLAMA + "/api/delete", json={"model": tag}, timeout=30)


# ---------- our own copy of the Ollama server ----------
# Ollama reads its memory settings only when it starts, so the app runs a private copy with settings that fit
# the model on the graphics card. It uses the same downloaded models and doesn't change the user's Ollama.
#   text:    cards are written from text, so the part of the model that sees pictures stays off the card (about 1 GB).
#   picture: that part is needed, so it goes on the card and the working memory is compressed.
_own, PID_FILE = None, None             # _own: {"proc", "url", "sig"}
MARGIN = {"text": "512", "picture": "1400"}        # MB of GPU memory to leave free after the text part is loaded


def server_env(kind, kv, port):
    env = {**os.environ, "OLLAMA_HOST": f"127.0.0.1:{port}", "OLLAMA_NUM_PARALLEL": "1", "OLLAMA_MAX_LOADED_MODELS": "1",
           "OLLAMA_NOPRUNE": "1", "OLLAMA_NO_CLOUD": "1", "LLAMA_ARG_FIT_TARGET": MARGIN[kind]}
    for k in ("OLLAMA_KV_CACHE_TYPE", "OLLAMA_FLASH_ATTENTION", "LLAMA_ARG_MMPROJ_OFFLOAD", "OLLAMA_CONTEXT_LENGTH"):
        env.pop(k, None)
    if kv == "q8_0":
        env.update(OLLAMA_KV_CACHE_TYPE="q8_0", OLLAMA_FLASH_ATTENTION="1")
    if kind == "text":
        env["LLAMA_ARG_MMPROJ_OFFLOAD"] = "0"
    return env


def stop_own():
    global _own
    if _own:
        p, _own = _own["proc"], None
        p.terminate()                   # Ollama ties its model process to itself, so this empties the card too
        try:
            p.wait(10)
        except subprocess.TimeoutExpired:
            p.kill()
        if PID_FILE:
            Path(PID_FILE).unlink(missing_ok=True)


def clear_leftover():
    """Ends a private server left behind if the app crashed. Checks it is really ours first."""
    import psutil
    try:
        pid, born = json.loads(Path(PID_FILE).read_text())
        p = psutil.Process(pid)
        if "ollama" in p.name().lower() and abs(p.create_time() - born) < 2:
            p.terminate()
    except (OSError, ValueError, TypeError, psutil.Error):
        pass


def own_server(kind, kv):
    """Address of the private server with these settings, or None if it can't be started."""
    global _own
    sig = kind, kv
    if _own and _own["sig"] == sig and _own["proc"].poll() is None:
        return _own["url"]
    stop_own()
    exe = ollama_exe()
    if not exe or "REVIEWER_OLLAMA" in os.environ:
        return None
    with socket.socket() as k:
        k.bind(("127.0.0.1", 0)); port = k.getsockname()[1]
    try:
        p = launch.start([exe, "serve"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, creationflags=NO_WINDOW,
                             env=server_env(kind, kv, port))
    except OSError:
        return None
    _own = {"proc": p, "url": f"http://127.0.0.1:{port}", "sig": sig}
    if PID_FILE:
        import psutil
        try:
            Path(PID_FILE).write_text(json.dumps([p.pid, psutil.Process(p.pid).create_time()]))
        except (OSError, psutil.Error):
            pass
    for _ in range(60):
        if p.poll() is not None:
            break
        try:
            requests.get(_own["url"] + "/api/version", timeout=1)
            return _own["url"]
        except requests.RequestException:
            time.sleep(0.25)
    stop_own()
    return None


def loaded(url):
    try:
        return requests.get(url + "/api/ps", timeout=5).json().get("models", [])
    except (requests.RequestException, ValueError):
        return []


_shared = set()                         # models this app loaded in the user's own Ollama


def unload():
    """Empties the graphics card before scans are read on it."""
    stop_own()
    for m in list(_shared):
        try:
            requests.post(OLLAMA + "/api/generate", json={"model": m, "keep_alive": 0}, timeout=20)
        except requests.RequestException:
            pass
        for _ in range(40):
            if not any(m in (x.get("name"), x.get("model")) for x in loaded(OLLAMA)):
                break
            time.sleep(0.25)
        else:
            raise gpu.Busy("The local AI is still using the graphics card.")
        _shared.discard(m)
    gpu.cleared("ai")


gpu.register("ai", unload)
atexit.register(stop_own)


def context_for(chars, cards=6, image=False):
    """Room the model needs for a request, in tokens. Kept small because it takes up GPU memory."""
    need = chars / 3 + 270 * cards + (1900 if image else 0)
    return next((n for n in (4096, 5120, 6144, 8192, 12288) if n >= need), 16384)


def ollama_chat(model, prompt, schema=None, image=None, device="auto", max_tokens=2600, ctx=None, kv="f16"):
    if not ollama_start():
        raise AIError("Ollama is not running. Open Settings to install or start it.", True)
    msg = {"role": "user", "content": prompt}
    if image:
        msg["images"] = [base64.b64encode(Path(image).read_bytes()).decode()]
    ctx = ctx or context_for(len(prompt), image=bool(image))
    body = {"model": model, "messages": [msg], "stream": False, "think": False, "keep_alive": "10m",
            "options": {"temperature": 0.2, "num_ctx": ctx, "num_predict": max_tokens}}
    if device == "cpu":
        body["options"]["num_gpu"] = 0
    if schema:
        body["format"] = schema
    try:
        with gpu.use("ai"):
            url = own_server("picture", "q8_0") if image else own_server("text", kv)
            r = _post(url, body) if url else None
            if r is None or r.status_code == 404:       # models kept somewhere only the user's own Ollama knows about
                stop_own(); url = OLLAMA
                _shared.add(model)
                r = _post(url, body)
            if r.status_code == 200:
                d = r.json()
                d["_ps"] = next((m for m in loaded(url) if model in (m.get("name"), m.get("model"))), {})
    except gpu.Busy as e:
        raise AIError(str(e))
    except requests.Timeout:
        raise AIError("The local AI took too long. Try a smaller model.")
    except requests.RequestException:
        raise AIError("Ollama stopped responding. It may have run out of memory. Try a smaller model.", True)
    if r.status_code == 404:
        raise AIError(f"The model {model} is not downloaded yet. Open Settings to download it.", True)
    if r.status_code != 200:
        t = r.text[:300]
        if "memory" in t.lower():
            raise AIError("Not enough memory for this model. Choose a smaller one in Settings.", True)
        raise AIError("Ollama error: " + t)
    return d.get("message", {}).get("content", ""), d


def _post(url, body):
    r = requests.post(url + "/api/chat", json=body, timeout=(10, 1200))
    if r.status_code == 400 and "think" in r.text.lower():
        body.pop("think", None)
        r = requests.post(url + "/api/chat", json=body, timeout=(10, 1200))
    return r


def speed_test(model, device):
    """Measures how fast the model writes and how much of it sits on the graphics card.
    If it doesn't fit, tries again with compressed working memory and keeps the faster setup."""
    def once(kv):
        _, d = ollama_chat(model, "Write six short true facts about water for a chemistry student.", device=device, max_tokens=160, ctx=4096, kv=kv)
        tps, m = d.get("eval_count", 0) / max(1e-9, d.get("eval_duration", 0) / 1e9), d["_ps"]
        pct = 100 * m.get("size_vram", 0) / max(1, m.get("size", 1)) if m else None
        return {"tps": round(tps, 1), "gpu_pct": None if pct is None else 99 if 99 <= pct < 100 else round(pct), "kv": kv, "setup": 2,
                "sec_per_card": round(220 / tps) if tps else None, "size_gb": round(m.get("size", 0) / 2**30, 1) if m else None}
    r = once("f16")
    if device != "cpu" and r["gpu_pct"] is not None and r["gpu_pct"] < 100:
        try:
            r2 = once("q8_0")
            r = max((r, r2), key=lambda x: x["tps"])
        except AIError:
            pass
    if not _shared:
        other = sum(m.get("size_vram", 0) for m in loaded(OLLAMA)) / 2**30
        if other > 0.2:
            r["other_gb"] = round(other, 1)
    return r
