"""Detects this computer's parts and recommends an AI for it."""
import json, os, platform, shutil, subprocess, sys
from pathlib import Path
import psutil

NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


def _run(cmd, timeout=15):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, creationflags=NO_WINDOW)
        return r.stdout if r.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def parse_nvidia(out):
    gpus = []
    for line in out.strip().splitlines():
        p = [x.strip() for x in line.split(",")]
        if len(p) == 4 and p[1].replace(".", "").isdigit():
            free = float(p[2]) if p[2].replace(".", "").isdigit() else 0
            gpus.append({"name": p[0], "vram_gb": round(float(p[1]) / 1024, 1), "free_gb": round(free / 1024, 1), "driver": p[3]})
    return gpus


def models_folder():
    return Path(os.environ.get("OLLAMA_MODELS") or Path.home() / ".ollama" / "models")


def free_gb(path):
    p = Path(path)
    while not p.exists() and p != p.parent:
        p = p.parent
    return round(shutil.disk_usage(p).free / 1e9, 1)


def scan():
    cpu = platform.processor() or "Unknown processor"
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as k:
                cpu = winreg.QueryValueEx(k, "ProcessorNameString")[0].strip()
        except OSError:
            pass
    smi = shutil.which("nvidia-smi") or r"C:\Windows\System32\nvidia-smi.exe"
    nvidia = parse_nvidia(_run([smi, "--query-gpu=name,memory.total,memory.free,driver_version", "--format=csv,noheader,nounits"]))
    names = []
    if sys.platform == "win32":
        out = _run(["powershell", "-NoProfile", "-NonInteractive", "-Command",
                    "@(Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name) | ConvertTo-Json -Compress"])
        try:
            v = json.loads(out)
            names = [v] if isinstance(v, str) else [x for x in v if x]
        except ValueError:
            pass
    other = [n for n in names if "nvidia" not in n.lower()]
    warn = ""
    if any("nvidia" in n.lower() for n in names) and not nvidia:
        warn = "An NVIDIA card is present, but its driver did not answer. Update the NVIDIA driver, then scan again."
    m = psutil.virtual_memory()
    return {"cpu": cpu, "cores": psutil.cpu_count(logical=False) or psutil.cpu_count(), "ram_gb": round(m.total / 2**30, 1),
            "ram_free_gb": round(m.available / 2**30, 1), "nvidia": nvidia, "other_gpus": other, "warning": warn,
            "models_folder": str(models_folder()), "disk_free_gb": free_gb(models_folder())}


USABLE = 0.87        # Windows keeps part of the card for itself, so an 8 GB card has about 7 GB for a model


DOWNLOADED = None        # where updates.py keeps a newer model list


def catalog():
    """The model list, with the card size each one needs when it writes cards (picture part off the card, 4096-token context).
    The one that came with the app, or a newer one from the internet."""
    cat = json.loads((Path(__file__).parent / "models.json").read_text(encoding="utf-8"))
    try:
        from .updates import good_list
        new = json.loads(Path(DOWNLOADED).read_text(encoding="utf-8")) if DOWNLOADED else None
        cat = new if new and good_list(new) and new["updated"] > cat["updated"] else cat
    except (OSError, ValueError):
        pass
    for m in cat["models"]:
        need = m["text_gb"] * 1e9 / 2**30 + m["kv_mb"] / 1024 + 0.5 + 0.5      # weights, context, work space, room to spare
        m["vram_gb"] = round(need / USABLE, 1)
    return cat


def recommend(hw, vram_limit=0, device="auto", installed=(), speed=None):
    speed, cat = speed or {}, catalog()
    vram = max([g["vram_gb"] for g in hw["nvidia"]], default=0) if device != "cpu" else 0
    if vram_limit:
        vram = min(vram, vram_limit)
    rows = []
    for m in cat["models"]:
        have = m["tag"] in installed
        gpu, cpu = m["vram_gb"] <= vram, m["ram_gb"] <= hw["ram_gb"] + 0.7   # Windows reports slightly under the sticker size
        disk = have or m["size_gb"] * 1.1 + 2 <= hw["disk_free_gb"]
        why = "" if disk and (gpu or cpu) else \
            f"Needs about {m['vram_gb']:g} GB of GPU memory or {m['ram_gb']} GB of RAM" if disk else \
            f"Needs about {m['size_gb'] * 1.1 + 2:.0f} GB of free storage"
        sp = speed.get(m["tag"])
        pct = (sp or {}).get("gpu_pct")
        # What the speed test found counts for more than the estimate.
        state = "cpu" if device == "cpu" or not hw["nvidia"] else "gpu" if pct == 100 else "mostly" if pct else "cpu" if pct == 0 else \
            "likely" if gpu or m["vram_gb"] <= max(g["vram_gb"] for g in hw["nvidia"]) else "cpu"
        rows.append({**m, "state": state, "old_test": bool(sp) and sp.get("setup") != 2, "installed": have, "gpu": gpu, "fits": disk and (gpu or cpu), "why_not": why, "labels": [],
                     "speed": sp})
    ok_gpu = [r for r in rows if r["fits"] and r["gpu"]]
    ok = [r for r in rows if r["fits"]]
    quick = lambda r: not r["speed"] or (r["speed"].get("sec_per_card") or 0) <= 30
    pool = [r for r in ok_gpu if quick(r)] or ok_gpu[:1]
    if not pool and ok:                        # processor only: stay small
        pool = [r for r in ok if r["rank"] <= 2 and quick(r)] or ok[:1]
    best = max(pool, key=lambda r: r["rank"], default=None)
    if best:
        f = [r for r in ok if r["rank"] < best["rank"]]
        if f:
            f[-1]["labels"].append("Faster")
    rows[-1]["labels"].append("Largest on the list")
    if vram >= 7.5 and best:
        route, text = "ollama", f"Your GPU has {vram:g} GB of memory, enough to run a good model on this computer for free."
    elif vram >= 4.8 and best:
        route, text = "gemini", f"With {vram:g} GB of GPU memory only a small model fits. A free Gemini key should write better questions."
    else:
        why = "No NVIDIA GPU was found" if not hw["nvidia"] and device != "cpu" else "The GPU can't hold a good model"
        if device == "cpu":
            why = "You chose to use the processor only"
        route = "gemini"
        text = why + ", so local AI would be slow. A free Gemini key is the better choice." + ("" if best else " Local AI does not fit on this computer.")
    if best:
        best["labels"].insert(0, "Recommended for this computer" if route == "ollama" else "Best fit if you use local AI")
    return {"route": route, "text": text, "models": rows, "best": best["tag"] if best else None,
            "updated": cat["updated"], "note": cat["note"], "others": cat.get("others", [])}


def better(advice, using):
    """A model on the list that is a step up from the one in use and fits on the graphics card, or None."""
    rows = {m["tag"]: m for m in advice["models"]}
    best, mine = rows.get(advice["best"]), rows.get(using)
    if not best or not mine or advice["route"] != "ollama" or best["rank"] <= mine["rank"] or best["installed"]:
        return None
    return {"tag": best["tag"], "name": best["name"], "size_gb": best["size_gb"]}
