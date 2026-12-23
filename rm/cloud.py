"""The cloud AIs, each used with the user's own key: Gemini, OpenAI and Claude. The app calls them only after the user allowed that AI."""
import base64, json, os, re, time
from pathlib import Path
import requests
from .ai import AIError

MAX_OUT = 16000                         # tokens one reply may use, so a runaway answer can't get expensive
_memory, _lists, _has = {}, {}, {}                # keys that could not be saved, and the models each key can use
problem = lambda who, text: None        # the app sets this, to remember that a key stopped working


class KeyProblem(AIError):
    """The company did not accept the key, or it has no credit left."""


class Provider:
    id = name = company = base = keys = limits = models_page = ""
    paid = True
    privacy = ""

    # each company's own way of asking
    def headers(self, key): raise NotImplementedError
    def fetch_models(self): raise NotImplementedError
    def body(self, model, prompt, want_json, image): raise NotImplementedError
    def path(self, model): raise NotImplementedError
    def text(self, d): raise NotImplementedError
    def auto(self, models, wanted): raise NotImplementedError

    def call(self, method, path, timeout=240, **kw):
        key = get_key(self.id)
        if not key:
            raise AIError(f"Add your {self.name} API key in Settings first.", True)
        try:
            return requests.request(method, os.environ.get(f"REVIEWER_{self.id.upper()}", self.base) + path, headers=self.headers(key),
                                    timeout=(15, timeout), allow_redirects=False, **kw)
        except requests.RequestException:
            raise AIError(f"Could not reach {self.name}. Check your internet connection.", True)

    def error(self, r):
        try:
            e = r.json()["error"]
            msg, kind = str(e.get("message") or ""), f"{e.get('code')} {e.get('type')} {e.get('status')}"
        except (ValueError, KeyError, TypeError, AttributeError):
            msg, kind = r.text[:200], ""
        key = get_key(self.id)
        msg = msg.replace(key, "[key]") if key else msg
        if re.search(r"insufficient_quota|credit balance|billing", kind + " " + msg, re.I):
            return KeyProblem(f"Your {self.name} account has no credit left, or billing isn't set up. Check it on {self.company}'s website.", True)
        if r.status_code == 401 or r.status_code in (400, 403) and re.search(r"api.?key", msg, re.I):
            return KeyProblem(f"{self.name} did not accept your API key. It may have been deleted or replaced. Check it in Settings.", True)
        if r.status_code == 404:
            return AIError(f"{self.name} no longer offers this model to your key. Choose another one in Settings.", True)
        return AIError(f"{self.name} error {r.status_code}: {msg[:250]}", r.status_code in (401, 403))

    def fail(self, r):
        e = self.error(r)
        if isinstance(e, KeyProblem):
            problem(self.id, str(e))
        raise e

    def models(self, fresh=False):
        """Models this key can use, newest first."""
        if fresh or self.id not in _lists:
            _lists[self.id] = self.fetch_models()
            problem(self.id, "")
        return _lists[self.id]

    def pick(self, choice, wanted=()):
        if choice and choice != "auto":
            return choice
        m = self.auto(self.models(), wanted)
        if not m:
            raise AIError(f"No usable {self.name} model was found for this key.", True)
        return m

    def spent(self, r):
        """Whether waiting won't help, because the allowance is used up."""
        return False

    def chat(self, choice, prompt, want_json=False, image=None, cancelled=lambda: False, wait=lambda s: None, wanted=()):
        model = self.pick(choice, wanted)
        if want_json and "json" not in prompt.lower():
            prompt += "\n\nReply with JSON only."
        body = self.body(model, prompt, want_json, base64.b64encode(Path(image).read_bytes()).decode() if image else None)
        for attempt in range(5):
            r = self.call("POST", self.path(model), json=body)
            if r.status_code == 200:
                text = self.text(r.json())
                problem(self.id, "")
                return text
            if r.status_code == 429 and self.spent(r):
                raise AIError(f"Today's free {self.name} limit is used up. It resets at midnight Pacific time. Press Continue later, or switch to another AI.", True)
            if r.status_code in (429, 500, 502, 503, 504, 529) and attempt < 4 and not isinstance(self.error(r), KeyProblem):
                secs = min(90, self.delay(r) or 8 * 2 ** attempt)
                wait(secs)
                for _ in range(secs * 2):
                    if cancelled():
                        raise AIError("Stopped.", True)
                    time.sleep(0.5)
                continue
            if r.status_code in (429, 529) and not isinstance(self.error(r), KeyProblem):
                raise AIError(f"{self.name} is limiting requests right now. Press Continue in a few minutes.", True)
            self.fail(r)

    def delay(self, r):
        m = re.search(r'"retryDelay":\s*"(\d+)', r.text)
        h = r.headers.get("retry-after", "")
        return int(m.group(1)) + 1 if m else int(float(h)) + 1 if re.fullmatch(r"\d+(\.\d+)?", h) else 0


def version_of(model):
    m = re.search(r"\d+(?:\.\d+)*", model)
    return tuple(int(x) for x in m.group().split(".")) if m else ()


class Gemini(Provider):
    id, name, company, paid = "gemini", "Gemini", "Google", False
    base = "https://generativelanguage.googleapis.com/v1beta"
    keys, limits = "https://aistudio.google.com/apikey", "https://aistudio.google.com/rate-limit"
    privacy = "The text of your notes, and any page pictures you ask it to read, are sent to Google. On a free key, Google may use them to improve its products. Don't use it for private files."

    def headers(self, key):
        return {"x-goog-api-key": key}

    def fetch_models(self):
        out, token = [], ""
        for _ in range(20):
            r = self.call("GET", "/models?pageSize=200" + (f"&pageToken={token}" if token else ""), timeout=20)
            if r.status_code != 200:
                self.fail(r)
            d = r.json()
            out += [m["name"].removeprefix("models/") for m in d.get("models", []) if "generateContent" in m.get("supportedGenerationMethods", [])]
            token = d.get("nextPageToken")
            if not token:
                break
        return sorted({m for m in out if re.fullmatch(r"gemini-[\d.]+-(flash|flash-lite|pro)", m)}, key=version_of, reverse=True)

    def auto(self, models, wanted):
        """The newest Flash-Lite, which has had the largest free daily allowance."""
        return next((m for kind in ("flash-lite", "flash") for m in models if m.endswith("-" + kind)), None)

    def path(self, model):
        return f"/models/{model}:generateContent"

    def body(self, model, prompt, want_json, image):
        parts = [{"text": prompt}] + ([{"inlineData": {"mimeType": "image/jpeg", "data": image}}] if image else [])
        b = {"contents": [{"role": "user", "parts": parts}], "generationConfig": {"temperature": 0.2}}
        if want_json:
            b["generationConfig"]["responseMimeType"] = "application/json"
        return b

    def text(self, d):
        c = (d.get("candidates") or [{}])[0]
        t = "".join(p.get("text", "") for p in c.get("content", {}).get("parts", []) if not p.get("thought"))
        if not t:
            raise AIError("Gemini returned nothing for this part (" + str(c.get("finishReason") or "blocked") + ").")
        return t

    def spent(self, r):
        return bool(re.search(r"per ?day", r.text, re.I))


class OpenAI(Provider):
    id, name, company = "openai", "OpenAI", "OpenAI"
    base = "https://api.openai.com/v1"
    keys, limits = "https://platform.openai.com/api-keys", "https://platform.openai.com/usage"
    privacy = "The text of your notes, and any page pictures you ask it to read, are sent to OpenAI. Every request is billed to your OpenAI account. A ChatGPT subscription doesn't cover it."
    SMALL = re.compile(r"-(luna|mini)$")
    OTHER = re.compile(r"audio|image|realtime|transcribe|tts|search|instruct|codex|chat|cyber|health|embed|turbo|moderation|vision|preview|-pro\b|nano|\d{4}-\d\d-\d\d|gpt-[34]")

    def headers(self, key):
        return {"Authorization": f"Bearer {key}"}

    def fetch_models(self):
        r = self.call("GET", "/models", timeout=20)
        if r.status_code != 200:
            self.fail(r)
        ms = [m for m in r.json().get("data", []) if re.match(r"gpt-\d", m.get("id", "")) and not self.OTHER.search(m["id"])]
        return [m["id"] for m in sorted(ms, key=lambda m: (version_of(m["id"]), m.get("created") or 0), reverse=True)]

    def auto(self, models, wanted):
        """A small model, because it is billed. The online model list says which; otherwise the newest small one."""
        return next((m for m in wanted if m in models), None) or next((m for m in models if self.SMALL.search(m)), None) or next(iter(models), None)

    def path(self, model):
        return "/chat/completions"

    def body(self, model, prompt, want_json, image):
        content = [{"type": "text", "text": prompt}] + ([{"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + image}}] if image else [])
        b = {"model": model, "messages": [{"role": "user", "content": content}], "max_completion_tokens": MAX_OUT}
        if want_json:
            b["response_format"] = {"type": "json_object"}
        return b

    def text(self, d):
        c = (d.get("choices") or [{}])[0]
        t = (c.get("message") or {}).get("content") or ""
        if not t:
            raise AIError("OpenAI returned nothing for this part (" + str((c.get("message") or {}).get("refusal") or c.get("finish_reason") or "empty")[:120] + ").")
        return t


class Claude(Provider):
    id, name, company = "claude", "Claude", "Anthropic"
    base = "https://api.anthropic.com/v1"
    keys, limits = "https://platform.claude.com/settings/keys", "https://platform.claude.com/usage"
    privacy = "The text of your notes, and any page pictures you ask it to read, are sent to Anthropic. Every request is billed to your Claude Console account. A Claude subscription doesn't cover it."

    def headers(self, key):
        return {"Authorization": f"Bearer {key}", "anthropic-version": "2026-10-21"}

    def fetch_models(self):
        r = self.call("GET", "/models?limit=1000", timeout=20)
        if r.status_code != 200:
            self.fail(r)
        ms = [m for m in r.json().get("data", []) if m.get("lifecycle", "active") == "active"]
        return [m["id"] for m in sorted(ms, key=lambda m: m.get("created_at") or "", reverse=True)]

    def auto(self, models, wanted):
        return next((m for m in wanted if m in models), None) or next((m for m in models if "haiku" in m), None) or next(iter(models), None)

    def path(self, model):
        return "/messages"

    def body(self, model, prompt, want_json, image):
        content = ([{"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": image}}] if image else []) + [{"type": "text", "text": prompt}]
        return {"model": model, "max_tokens": MAX_OUT, "messages": [{"role": "user", "content": content}]}

    def text(self, d):
        t = "".join(b.get("text", "") for b in d.get("content", []) if b.get("type") == "text")
        if not t:
            raise AIError("Claude returned nothing for this part (" + str(d.get("stop_reason") or "empty") + ").")
        return t


ALL = {p.id: p for p in (Gemini(), OpenAI(), Claude())}


# ---------- keys ----------
def get_key(who):
    if _memory.get(who):
        return _memory[who]
    try:
        import keyring
        return keyring.get_password("ReviewerMaker", who)
    except Exception:
        return None


def has_key(who):
    """The same question many times a minute, so Windows is only asked once."""
    if who not in _has:
        _has[who] = bool(get_key(who))
    return _has[who]


def set_key(who, key):
    """Saves in Windows Credential Manager. Returns False if it could only be kept until the app closes."""
    _lists.pop(who, None)
    _has.pop(who, None)
    _memory[who] = key or None
    try:
        import keyring
        if key:
            keyring.set_password("ReviewerMaker", who, key)
        elif keyring.get_password("ReviewerMaker", who):
            keyring.delete_password("ReviewerMaker", who)
        return not key or keyring.get_password("ReviewerMaker", who) == key
    except Exception:
        return not key


def try_key(who, key):
    """Checks a new key before it replaces the old one. The list of models is free to ask for. Returns whether it could be saved."""
    old = get_key(who)
    _memory[who] = key
    _lists.pop(who, None)
    try:
        ALL[who].models(fresh=True)
    except AIError as e:
        _memory[who] = old
        _lists.pop(who, None)
        raise AIError(str(e).replace("your API key. It may have been deleted or replaced. Check it in Settings.", "that key. Copy it again from " + ALL[who].company + ", with nothing before or after it.")
                      + (" Your old key is still saved." if old else ""))
    return set_key(who, key)
