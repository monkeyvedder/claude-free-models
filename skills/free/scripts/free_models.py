#!/usr/bin/env python3
"""free-models: one CLI for free LLMs on several OpenAI-compatible providers.

A provider is ACTIVE when it has an API key. You pick a model by FAMILY ("kimi", "glm",
"nemotron ultra"...) and the script resolves it against the LIVE catalogue of every active
provider, always choosing the newest version (ties go to the provider listed first).
Catalogues are cached for 6 h; --refresh forces a reload and reports new/retired models.

Keys (never printed): one file per provider in ~/.config/free-models/<provider>.env
(override the folder with FREE_MODELS_KEY_DIR) containing a single line, e.g.
    NVIDIA_API_KEY=nvapi-...
Environment variables with the same name take precedence. Run --providers to see them all.

Usage:
  free_models.py kimi "Summarise this text"           # search every active provider
  free_models.py kimi "Review this" --file app.py     # attach files (repeatable)
  free_models.py kimi - < prompt.txt                  # prompt from stdin ("-")
  free_models.py "nemotron ultra" "..." --system "You are a strict reviewer"
  free_models.py lightning "..." -p openrouter        # force a provider
  free_models.py moonshotai/kimi-k3.1-pro "..."       # exact model ID
  free_models.py --info                               # full table: params, context, speed...
  free_models.py --bench [--stale] [filter]           # measure first-token latency and tok/s
  free_models.py --list [filter] | --latest | --resolve kimi | --providers | --refresh
  free_models.py --picker                             # JSON for the click-to-pick selector
  free_models.py --fav | --fav add glm | --fav remove glm   # favorite families (max 3)

If a provider is rate-limited, overloaded or no longer serves the model, the script retries
once and then falls back to the same model on another active provider (--no-fallback to stop).
Reasoning goes to stderr, the answer to stdout.
No dependencies: Python 3.10+ standard library only (uses certifi's CA bundle if installed).
"""
from __future__ import annotations

import argparse
import base64
import json
import mimetypes
import os
import re
import ssl
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

if sys.version_info < (3, 10):
    sys.exit(f"free-models needs Python 3.10 or newer (this is {sys.version.split()[0]}).")

VERSION = "1.0.0"
HOME = Path.home()
KEY_DIR = Path(os.environ.get("FREE_MODELS_KEY_DIR") or HOME / ".config" / "free-models")
CACHE_DIR = HOME / ".cache" / "free-models"
CACHE_TTL = 6 * 3600
STALE_DAYS = 7
MAX_FILE_CHARS = 400_000  # per attached file; bigger files are refused

# Order = priority on equal versions. Free-tier notes checked on 2026-12-10; see
# references/providers.md. Cerebras (paid trial only) and GitHub Models (retired) are left out.
PROVIDERS = {
    "nvidia": dict(base="https://integrate.api.nvidia.com/v1", key="NVIDIA_API_KEY",
                   url="https://build.nvidia.com/settings/api-keys",
                   note="free prototyping tier (~40 requests/min, not officially published)"),
    "openrouter": dict(base="https://openrouter.ai/api/v1", key="OPENROUTER_API_KEY",
                       free_suffix=":free", url="https://openrouter.ai/keys",
                       note="':free' models only: 20 requests/min, 50/day (1000/day after buying 10 credits)"),
    "groq": dict(base="https://api.groq.com/openai/v1", key="GROQ_API_KEY",
                 url="https://console.groq.com/keys",
                 note="free plan with per-model limits"),
    "google": dict(base="https://generativelanguage.googleapis.com/v1beta/openai/",
                   key="GEMINI_API_KEY", strip="models/", url="https://aistudio.google.com/apikey",
                   note="Gemini Flash/Flash-Lite free; free-tier data IS used to improve Google products"),
    "sambanova": dict(base="https://api.sambanova.ai/v1", key="SAMBANOVA_API_KEY",
                      url="https://cloud.sambanova.ai/apis",
                      note="free without a payment method; few models, 20 requests/min and 20/day"),
    "mistral": dict(base="https://api.mistral.ai/v1", key="MISTRAL_API_KEY",
                    url="https://console.mistral.ai/api-keys",
                    note="Experiment plan is free, but Mistral may train on your requests; phone number required"),
}

ALIASES = {"ultra": "nemotron ultra", "vl": "nemotron vl", "lightning": "nemotron lightning",
           "nemotron-vl": "nemotron vl", "nemotron-ultra": "nemotron ultra",
           "nemotron-lightning": "nemotron lightning"}

KNOWN_FAMILIES = ["nemotron", "kimi", "gemma", "glm", "gemini", "minimax", "mistral", "qwen",
                  "deepseek", "llama", "gpt-oss", "step", "inkling", "laguna"]

# Favorite FAMILIES (never pinned IDs, so the newest version is still resolved) shown first in the picker.
DEFAULT_FAVORITES = ["nemotron ultra", "kimi", "glm"]
MAX_FAVORITES = 3  # the picker has 4 option slots; one is "Others…"
VARIANTS = {"nemotron": ["ultra", "lightning", "bolt", "vl"]}  # families worth a second question in the picker

# Not chat models: excluded unless the query names them explicitly.
NON_CHAT = re.compile(r"embed|rerank|reward|guard|safety|retriev|clip|translate|detector|"
                      r"gliner|topic-control|calibration|parse|cosmos|starcoder|decider|"
                      r"whisper|tts|orpheus|playai|imagen|veo|aqa|image|audio|moderation|(?<![a-z])ocr(?![a-z])", re.I)
# Vision/multimodal variants: used only when asked for ("vl", "omni") or when an image is attached.
VISION = re.compile(r"(?:^|[-_/.])(?:vl|omni|vision)(?:$|[-_:.])", re.I)
VISION_WORDS = {"vl", "omni", "vision"}

# Files that must never be sent to a provider (attachments are checked against this).
SENSITIVE = re.compile(r"(?:^|[\\/])(?:\.ssh|\.aws|\.gnupg|\.kube|\.docker)(?:[\\/]|$)"
                       r"|(?:^|[\\/])\.env(?:\.[^\\/]*)?$|\.(?:pem|key|p12|pfx|kdbx)$"
                       r"|(?:^|[\\/])id_(?:rsa|dsa|ecdsa|ed25519)[^\\/]*$"
                       r"|(?:^|[\\/])(?:credentials|secrets?)(?:\.[^\\/]*)?$", re.I)

BENCH_PROMPT = "Write the numbers from 1 to 40 separated by commas, nothing else."
SKIP_BENCH = re.compile(r"toolcall|^openrouter/free$")  # tool-only model and random router
RETRYABLE = {0, 408, 429, 500, 502, 503, 504}  # 0 = network error / timeout


def warn(msg: str):
    print(msg, file=sys.stderr, flush=True)


# ---------- keys ----------
def _read_env_file(path: Path) -> dict:
    out = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, _, v = line.partition("=")
                out[k.removeprefix("export ").strip()] = v.strip().strip("'\"")
    return out


def key_file(provider: str) -> Path:
    return KEY_DIR / f"{provider}.env"


_warned_perms = set()


def _check_permissions(path: Path):
    """On Linux/macOS, warn once if a key file is readable by other users."""
    if os.name == "posix" and path.is_file() and path not in _warned_perms and path.stat().st_mode & 0o077:
        _warned_perms.add(path)
        print(f"[warning] {path} is readable by other users; run: chmod 600 {path}", file=sys.stderr)


def get_key(provider: str) -> str | None:
    name = PROVIDERS[provider]["key"]
    value = os.environ.get(name)
    if not value:
        _check_permissions(key_file(provider))
        value = _read_env_file(key_file(provider)).get(name)
    return value if value and "YOUR_API_KEY" not in value else None


def active() -> list[str]:
    return [p for p in PROVIDERS if get_key(p)]


def require_key(provider: str) -> str:
    key = get_key(provider)
    if not key:
        cfg = PROVIDERS[provider]
        sys.exit(f"{provider} has no key: put {cfg['key']}=... in {key_file(provider)} "
                 f"(get one at {cfg['url']}).")
    return key


# ---------- minimal OpenAI-compatible HTTP client (standard library only) ----------
class APIError(Exception):
    def __init__(self, status: int, detail: str, retry_after: float | None = None):
        super().__init__(f"HTTP {status}: {detail}" if status else detail)
        self.status = status
        self.retry_after = retry_after

    @property
    def no_quota(self) -> bool:
        """429 with a zero limit: the plan has no free quota for this model, so waiting never helps."""
        return self.status == 429 and re.search(r"limit:\s*0\b", str(self)) is not None

    @property
    def kind(self) -> str:
        """Short label stored by --bench; 'NotFoundError' marks models that are listed but not served."""
        return {404: "NotFoundError", 429: "RateLimitError", 401: "AuthError",
                403: "AuthError"}.get(self.status, f"HTTP {self.status}" if self.status else "NetworkError")


def _ssl_context() -> ssl.SSLContext:
    try:
        import certifi  # optional: fixes Pythons without system CA certificates
        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


SSL_CTX = _ssl_context()


def _request(provider: str, path: str, body: dict | None = None, timeout: int = 300):
    req = urllib.request.Request(
        PROVIDERS[provider]["base"].rstrip("/") + path,
        data=json.dumps(body).encode() if body is not None else None,
        method="POST" if body is not None else "GET",
        headers={"Authorization": f"Bearer {require_key(provider)}",
                 "Content-Type": "application/json", "User-Agent": f"free-models-skill/{VERSION}"})
    try:
        return urllib.request.urlopen(req, timeout=timeout, context=SSL_CTX)
    except urllib.error.HTTPError as e:
        try:
            retry_after = float(e.headers.get("Retry-After") or 0) or None
        except ValueError:
            retry_after = None
        raise APIError(e.code, e.read().decode("utf-8", "replace")[:500], retry_after) from None
    except urllib.error.URLError as e:
        if isinstance(e.reason, ssl.SSLCertVerificationError):
            raise APIError(0, "SSL certificate verification failed. On macOS run 'Install "
                              "Certificates.command' in your Python folder, or 'pip install certifi'.") from None
        raise APIError(0, f"network error: {e.reason}") from None
    except TimeoutError:
        raise APIError(0, "timed out") from None


def list_models(provider: str) -> list[dict]:
    with _request(provider, "/models", timeout=60) as resp:
        return json.load(resp).get("data", [])


def stream_chat(provider: str, body: dict, timeout: int = 300):
    """Yield ("delta", dict) for each streamed choice and ("usage", dict) when the server reports it."""
    try:
        with _request(provider, "/chat/completions", dict(body, stream=True), timeout) as resp:
            for raw in resp:
                line = raw.decode("utf-8", "replace").strip()
                if not line.startswith("data:"):
                    continue  # blank lines and keep-alive comments
                payload = line[5:].strip()
                if payload == "[DONE]":
                    return
                try:
                    chunk = json.loads(payload)
                except json.JSONDecodeError:
                    continue
                if chunk.get("error"):
                    err = chunk["error"]
                    code = err.get("code") if isinstance(err, dict) else None
                    raise APIError(code if isinstance(code, int) else 0, json.dumps(err)[:500])
                for choice in chunk.get("choices") or []:
                    yield "delta", choice.get("delta") or {}
                if chunk.get("usage"):
                    yield "usage", chunk["usage"]
    except TimeoutError:
        raise APIError(0, "timed out while streaming") from None


# ---------- catalogue and model resolution ----------
def _filter(ids, cfg, paid):
    suffix = cfg.get("free_suffix")
    # "openrouter/free" is OpenRouter's free router (it picks a random ':free' model).
    return [i for i in ids if paid or not suffix or i.endswith(suffix) or i == "openrouter/free"]


def _read_json(path: Path) -> dict:
    """A missing or damaged cache file is just an empty cache."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _write_json(path: Path, obj) -> None:
    """Write atomically, so a parallel run (e.g. the background benchmark) never reads half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(obj), encoding="utf-8")
    os.replace(tmp, path)


def catalog(provider: str, refresh: bool = False, paid: bool = False) -> list[str]:
    cfg = PROVIDERS[provider]
    cache = CACHE_DIR / f"{provider}.json"
    data = _read_json(cache)
    old = data.get("ids") or []
    if old and not refresh and time.time() - data.get("t", 0) < CACHE_TTL:
        return _filter(old, cfg, paid)
    try:
        ids = sorted(m["id"].removeprefix(cfg.get("strip", "")) for m in list_models(provider))
    except (APIError, ValueError) as e:  # offline or bad key: fall back to the stale cache
        warn(f"[warning] {provider}: could not refresh the catalogue ({e})"
             + ("; using cache." if old else "."))
        return _filter(old, cfg, paid)
    _write_json(cache, {"t": time.time(), "ids": ids})
    new, gone = sorted(set(ids) - set(old)), sorted(set(old) - set(ids))
    if old and new:
        warn(f"[new models on {provider}] " + ", ".join(new))
    if old and gone:
        warn(f"[models retired from {provider}] " + ", ".join(gone))
    return _filter(ids, cfg, paid)


def _size(mid: str) -> float:
    sizes = [float(x) for x in re.findall(r"(?<![a-z\d.])(\d+(?:\.\d+)?)b\b", mid.lower())]
    return max(sizes, default=0.0)


def _rank(mid: str, family: str):
    """(version right after the family name, size). Bigger = newer."""
    name = mid.lower()
    tail = name.split(family, 1)[1] if family in name else name
    tail = re.sub(r"\d+(?:\.\d+)?[bm]\b|\ba\d+b\b|\be\d+b\b|\d{4,}", " ", tail)  # sizes, dates
    m = re.search(r"\d+(?:\.\d+)*", tail)
    version = tuple(int(x) for x in m.group().split(".")) if m else (0,)
    return version, _size(mid)


def _tokens(query: str) -> list[str]:
    q = ALIASES.get(query.lower(), query)
    return [t for t in re.split(r"[\s:/_-]+", q.lower()) if t]


def _cands(query: str, ids: list[str]) -> list[str]:
    tokens = _tokens(query)
    cands = [i for i in ids if all(t in i.lower() for t in tokens)]
    if not NON_CHAT.search(" ".join(tokens)):
        cands = [i for i in cands if not NON_CHAT.search(i)]
    return cands


def best(query: str, cats: dict[str, list[str]], image: bool = False) -> tuple[str, str] | None:
    """Pick (provider, model) for a query from {provider: ids}; dict order = provider priority."""
    for p, ids in cats.items():  # exact ID
        if query in ids:
            return p, query
    tokens = _tokens(query)
    if not tokens:
        return None
    pool = [(n, p, i) for n, (p, ids) in enumerate(cats.items()) for i in _cands(query, ids)]
    wants_vision = image or bool(VISION_WORDS & set(tokens))
    preferred = [c for c in pool if bool(VISION.search(c[2])) == wants_vision]
    pool = preferred or pool  # text-only by default; vision variants when asked or with an image
    if not pool:
        return None
    n, p, i = max(pool, key=lambda c: (_rank(c[2], tokens[0]), -c[0]))
    return p, i


def live_catalogs(provs: list[str], refresh=False, paid=False) -> dict[str, list[str]]:
    """Catalogues without the models known to be listed-but-not-served (404 in --bench or a call)."""
    bench = load_bench()
    return {p: [i for i in catalog(p, refresh, paid) if bench.get(f"{p}/{i}", {}).get("err") != "NotFoundError"]
            for p in provs}


def pick(query: str, provs: list[str], refresh=False, paid=False, image=False) -> tuple[str, str]:
    found = best(query, live_catalogs(provs, refresh, paid), image)
    if not found:
        sys.exit(f"No model on {', '.join(provs)} matches '{query}'. Try --info.")
    return found


def ordered(provider: str, ids: list[str]) -> list[str]:
    """Known families first (newest first), then everything else."""
    out, seen = [], set()
    for fam in KNOWN_FAMILIES:
        ms = [i for i in ids if fam in i.lower() and not NON_CHAT.search(i) and i not in seen]
        ms.sort(key=lambda i: _rank(i, fam), reverse=True)
        out += ms
        seen.update(ms)
    return out + [i for i in ids if i not in seen and not NON_CHAT.search(i)]


def favorites_file() -> Path:
    return KEY_DIR / "favorites"


def load_favorites() -> list[str]:
    """Favorite families, one per line. A missing or undecodable file gives the defaults; an empty one, none."""
    try:
        text = favorites_file().read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return list(DEFAULT_FAVORITES)
    out: list[str] = []
    for line in text.splitlines():
        fam = " ".join(line.split()).lower()
        if fam and not fam.startswith("#") and fam not in out:
            out.append(fam)
    return out[:MAX_FAVORITES]


def save_favorites(favs: list[str]) -> None:
    path = favorites_file()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    tmp.write_text("".join(f"{f}\n" for f in favs), encoding="utf-8")
    os.replace(tmp, path)


def change_favorite(action: str, family: str, cats: dict[str, list[str]]) -> list[str]:
    """Add or remove a favorite family and save. `cats` (may be empty) is used to validate additions."""
    fam = " ".join(family.split()).lower()
    if action not in ("add", "remove") or not fam:
        sys.exit("Use: --fav add <family> | --fav remove <family> | --fav")
    favs = load_favorites()
    if action == "add":
        if fam in favs:
            return favs
        if len(favs) >= MAX_FAVORITES:
            sys.exit(f"Already {MAX_FAVORITES} favorites ({', '.join(favs)}). Remove one first.")
        if cats and not best(fam, cats):
            sys.exit(f"No model on {', '.join(cats)} matches '{fam}'. Try --latest.")
        favs.append(fam)
    else:
        if fam not in favs:
            return favs
        favs.remove(fam)
    save_favorites(favs)
    return favs


def _entry(query: str, cats: dict[str, list[str]]) -> dict | None:
    found = best(query, cats)
    return {"query": query, "provider": found[0], "model": found[1]} if found else None


def build_picker(cats: dict[str, list[str]]) -> dict:
    """Data for the click-to-pick selector: resolvable favorites, then every other known family
    (with the variants that resolve to a different model)."""
    favorites = [e for q in load_favorites() if (e := _entry(q, cats))]
    covered = {f["query"].split()[0] for f in favorites}
    others = []
    for fam in KNOWN_FAMILIES:
        e = None if fam in covered else _entry(fam, cats)
        if not e:
            continue
        variants = [v for w in VARIANTS.get(fam, []) if (v := _entry(f"{fam} {w}", cats)) and v["model"] != e["model"]]
        others.append({"family": fam, **e, "variants": variants})
    return {"favorites": favorites, "others": others}


def _norm(slug: str) -> str:
    slug = re.sub(r"-preview$|:.*$", "", slug.lower())
    return re.sub(r"-?\d+(?:\.\d+)?[bt]\b|-?\ba\d+b\b|-?\be\d+b\b", "", slug)


def equivalents(pv: str, mid: str, cats: dict[str, list[str]]) -> list[tuple[str, str]]:
    """The same model on other providers (same name; same size when both IDs state one)."""
    key, size = _norm(mid.split("/", 1)[-1]), _size(mid)
    out = []
    for p, ids in cats.items():
        if p == pv:
            continue
        for i in ids:
            s = _size(i)
            if _norm(i.split("/", 1)[-1]) == key and (not size or not s or s == size):
                out.append((p, i))
                break
    return out


# ---------- prompt assembly ----------
def read_attachment(path: str, allow_sensitive: bool) -> str:
    p = Path(path).expanduser()
    resolved = p.resolve()
    if resolved.is_relative_to(KEY_DIR.resolve()):
        sys.exit(f"Refusing to send {path}: it is inside the API key folder.")
    if SENSITIVE.search(str(resolved)) and not allow_sensitive:
        sys.exit(f"Refusing to send {path}: it looks like a secret (keys, .env, credentials). "
                 "Only if the user explicitly asked for it, add --allow-sensitive.")
    if not p.is_file():
        sys.exit(f"File not found: {path}")
    text = p.read_text(encoding="utf-8", errors="replace")
    if len(text) > MAX_FILE_CHARS:
        sys.exit(f"{path} has {len(text):,} characters (limit {MAX_FILE_CHARS:,}); send only the relevant part.")
    return text


def build_prompt(prompt: str | None, files: list[str], allow_sensitive: bool) -> str:
    if prompt == "-":
        prompt = sys.stdin.read()
    parts = [prompt or ""]
    for f in files:
        parts.append(f"\n\n--- file: {f} ---\n```\n{read_attachment(f, allow_sensitive)}\n```")
    text = "".join(parts).strip()
    if not text:
        sys.exit("Empty prompt: pass text, '-' to read stdin, or --file.")
    return text


def _image_part(path: str) -> dict:
    mime = mimetypes.guess_type(path)[0] or "image/png"
    data = base64.b64encode(Path(path).read_bytes()).decode()
    return {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{data}"}}


def build_body(model, prompt, image=None, system=None, max_tokens=16384, temperature=None, thinking=None) -> dict:
    content = prompt if not image else [{"type": "text", "text": prompt}, _image_part(image)]
    messages = ([{"role": "system", "content": system}] if system else []) + [{"role": "user", "content": content}]
    body = {"model": model, "messages": messages, "max_tokens": max_tokens}
    if "nemotron" in model.lower():
        body["temperature"], body["top_p"] = 1.0, 0.95  # NVIDIA's recommended sampling
        if thinking is None and "ultra" in model.lower():
            thinking = True
        if thinking is not None:
            body["chat_template_kwargs"] = {"enable_thinking": thinking}
    if temperature is not None:
        body["temperature"] = temperature
    return body


# ---------- chat with retry and fallback ----------
def mark_unavailable(pv: str, mid: str):
    res = load_bench()
    res[f"{pv}/{mid}"] = dict(err="NotFoundError", t=time.time())
    save_bench(res)


class AllUnavailable(Exception):
    """Every attempt answered 404 or had no free quota: the caller can resolve the family again (they are now excluded)."""


def ask(attempts: list[tuple[str, str]], prompt: str, image=None, system=None, max_tokens=16384,
        temperature=None, thinking=None) -> str:
    """Stream the answer from the first attempt that works. Retries once on rate limits, overload
    and network errors; on 404 or a second failure moves to the next (provider, model)."""
    if thinking is not None and not any("nemotron" in m.lower() for _, m in attempts):
        warn("[warning] --think/--no-think only applies to Nemotron; ignored.")
    last, only_404 = None, True
    for n, (pv, mid) in enumerate(attempts):
        if n:
            warn(f"[fallback] trying the same model on {pv}")
        warn(f"[model] {pv}/{mid}")
        body = build_body(mid, prompt, image, system, max_tokens, temperature, thinking)
        for retry in range(2):
            started, answer = False, []
            try:
                for kind, data in stream_chat(pv, body):
                    if kind != "delta":
                        continue
                    reasoning = data.get("reasoning_content") or data.get("reasoning")
                    if reasoning:
                        started = True
                        print(reasoning, end="", file=sys.stderr, flush=True)
                    if data.get("content"):
                        started = True
                        print(data["content"], end="", flush=True)
                        answer.append(data["content"])
                print()
                return "".join(answer)
            except APIError as e:
                last = e
                if started:  # cannot resume a half-streamed answer
                    sys.exit(f"\nError from {pv}/{mid} in the middle of the answer: {e}")
                if e.status == 404 or e.no_quota:
                    mark_unavailable(pv, mid)
                    why = "is listed but not served (404)" if e.status == 404 else "has no free quota (429, limit 0)"
                    warn(f"[warning] {pv}/{mid} {why}; marked unavailable.")
                    break
                only_404 = False
                if e.status in RETRYABLE and retry == 0:
                    wait = min(e.retry_after or 5, 30)
                    warn(f"[retry] {pv}: {e.kind}; retrying in {wait:.0f} s")
                    time.sleep(wait)
                    continue
                if e.status in RETRYABLE:
                    break  # second failure: try the next provider
                sys.exit(f"Error from {pv}/{mid}: {e}")  # 400/401/403...: retrying won't help
    if only_404:
        raise AllUnavailable()
    sys.exit(f"All attempts failed. Last error: {last}")


# ---------- model sheets (--info) and speed (--bench) ----------
def _params(mid: str) -> str:
    s = mid.lower()
    tot = re.findall(r"(?<![a-z\d.])(\d+(?:\.\d+)?)([bt])\b", s)
    act = re.findall(r"\ba(\d+(?:\.\d+)?)b\b", s)
    eff = re.findall(r"\be(\d+(?:\.\d+)?)b\b", s)
    if tot:
        n, u = max(tot, key=lambda x: float(x[0]) * (1000 if x[1] == "t" else 1))
        return f"{n}{u.upper()}" + (f" ({act[0]}B active)" if act else "")
    return f"{eff[0]}B" if eff else "—"


def _short_desc(text: str | None) -> str:
    if not text:
        return ""
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)  # markdown links -> text
    text = re.sub(r"\s+", " ", text).strip()
    first = re.split(r"(?<=[.!?])\s", text, maxsplit=1)[0]
    return first if len(first) <= 200 else first[:197].rstrip() + "…"


def meta_index(refresh: bool = False) -> dict:
    """OpenRouter publishes context, max output, modalities and a description for ~350 models;
    we cross-match them with any provider. Needs an OpenRouter key; without one columns show '—'."""
    cache = CACHE_DIR / "meta.json"
    d = {} if refresh else _read_json(cache)
    if d.get("v") == 2 and time.time() - d.get("t", 0) < CACHE_TTL:
        return d.get("m") or {}
    if not get_key("openrouter"):
        return {}
    try:
        data = list_models("openrouter")
    except (APIError, ValueError) as e:
        warn(f"[warning] could not read OpenRouter metadata ({e}).")
        return {}
    m = {}
    for d in data:
        tp, ar = d.get("top_provider") or {}, d.get("architecture") or {}
        m[d["id"]] = dict(ctx=d.get("context_length"), out=tp.get("max_completion_tokens"),
                          inp=ar.get("input_modalities"), reasoning=bool(d.get("reasoning")),
                          open=d.get("is_open_weight"), desc=_short_desc(d.get("description")))
    _write_json(cache, {"t": time.time(), "v": 2, "m": m})
    return m


def find_meta(mid: str, meta: dict):
    if mid in meta:
        return meta[mid]
    by_slug = {k.split("/", 1)[-1]: v for k, v in meta.items()}
    slug = mid.split("/", 1)[-1]
    if slug in by_slug:
        return by_slug[slug]
    n = _norm(slug)
    for k, v in by_slug.items():
        if _norm(k) == n:
            return v
    cands = [k for k in by_slug if _norm(k).startswith(n)] if len(n) > 6 else []
    return by_slug[min(cands, key=len)] if cands else None


def _k(n):
    return "—" if not n else (f"{n / 1_000_000:.2g}M" if n >= 1_000_000 else f"{round(n / 1000)}K")


def bench_file() -> Path:
    return CACHE_DIR / "bench.json"


def load_bench() -> dict:
    return _read_json(bench_file())


def save_bench(res: dict):
    _write_json(bench_file(), res)


def bench_one(pv: str, mid: str) -> dict:
    body = {"model": mid, "messages": [{"role": "user", "content": BENCH_PROMPT}], "max_tokens": 300,
            "stream_options": {"include_usage": True}}
    for attempt in range(2):
        t0, first, chunks, usage = time.time(), None, 0, None
        try:
            for kind, d in stream_chat(pv, body, timeout=180):
                if kind == "usage":
                    usage = d
                elif d.get("content") or d.get("reasoning_content") or d.get("reasoning"):
                    chunks += 1
                    first = first or time.time()
            break
        except APIError as e:
            if e.status == 400 and attempt == 0:  # provider rejects stream_options: measure by chunks
                body.pop("stream_options")
                continue
            return dict(err=e.kind, t=time.time())
        except (OSError, ValueError) as e:
            return dict(err=type(e).__name__, t=time.time())
    end = time.time()
    if not first:
        return dict(err="no response", t=time.time())
    tokens = (usage or {}).get("completion_tokens")
    exact = bool(tokens)
    return dict(ttft=round(first - t0, 1), tps=round((tokens or chunks) / max(end - first, 0.1), 1),
                exact=exact, total=round(end - t0, 1), t=time.time())


def run_bench(provs: list[str], filt: str | None, stale_only: bool = False):
    from concurrent.futures import ThreadPoolExecutor
    res = load_bench()
    limit = time.time() - STALE_DAYS * 86400
    jobs = [(pv, i) for pv in provs for i in ordered(pv, catalog(pv))
            if not SKIP_BENCH.search(i) and (not filt or filt.lower() in i.lower())
            and (not stale_only or res.get(f"{pv}/{i}", {}).get("t", 0) < limit)]
    if not jobs:
        warn("[bench] everything is measured and up to date.")
        return
    warn(f"[bench] measuring {len(jobs)} model(s)...")

    def work(job):
        r = bench_one(*job)
        shown = r.get("err") or f"{r['ttft']}s, {r['tps']} tok/s{'' if r['exact'] else ' (approx.)'}"
        warn(f"[bench] {job[0]}/{job[1]}: {shown}")
        return job, r

    with ThreadPoolExecutor(max_workers=4) as ex:
        new = {f"{job[0]}/{job[1]}": r for job, r in ex.map(work, jobs)}
    res = load_bench()  # re-read: a query may have marked a model unavailable meanwhile
    res.update(new)
    save_bench(res)


def print_info(provs: list[str], filt: str | None):
    meta, bench, n, about = meta_index(), load_bench(), 0, []
    print("| # | Provider | Model | Params | Context | Max output | Inputs | Reasoning | Open weights "
          "| First token | Speed |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    for pv in provs:
        for mid in ordered(pv, catalog(pv)):
            n += 1
            if filt and filt.lower() not in mid.lower():
                continue
            m = find_meta(mid, meta) or {}
            b = bench.get(f"{pv}/{mid}")
            if b is None:
                t1 = sp = "not measured"
            elif b.get("err") == "NotFoundError":
                t1, sp = "UNAVAILABLE", "404 (listed but not served)"
            elif b.get("err"):
                t1, sp = "error", b["err"]
            else:
                t1, sp = f"{b['ttft']} s", f"{'' if b.get('exact') else '~'}{b['tps']} tok/s"
            yes_no = lambda v: "yes" if v else ("no" if m else "—")  # noqa: E731
            print(f"| {n} | {pv} | `{mid}` | {_params(mid)} | {_k(m.get('ctx'))} | {_k(m.get('out'))} | "
                  f"{'+'.join(m.get('inp') or []) or '—'} | {yes_no(m.get('reasoning'))} | "
                  f"{yes_no(m.get('open'))} | {t1} | {sp} |")
            about.append(f"{n}. {m.get('desc') or '(no description published)'}")
    if about:
        print("\nAbout each model (from OpenRouter's descriptions):\n")
        print("\n".join(about))


# ---------- CLI ----------
def main():
    for s in (sys.stdout, sys.stderr, sys.stdin):
        if s is not None and hasattr(s, "reconfigure"):
            s.reconfigure(encoding="utf-8")  # correct accents on the Windows console
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("model", nargs="?", help="family, alias or exact model ID (filter for --list/--info/--bench)")
    p.add_argument("prompt", nargs="?", help="the prompt; '-' reads it from stdin")
    p.add_argument("-p", "--provider", choices=PROVIDERS, help="force a provider (default: every active one)")
    p.add_argument("-f", "--file", action="append", default=[], help="attach a text file (repeatable)")
    p.add_argument("--system", help="system instruction for the model")
    p.add_argument("--image", help="attach an image (prefers vision models)")
    p.add_argument("--max-tokens", type=int, default=16384)
    p.add_argument("--temperature", type=float)
    g = p.add_mutually_exclusive_group()
    g.add_argument("--think", dest="thinking", action="store_true", default=None, help="Nemotron: reasoning on")
    g.add_argument("--no-think", dest="thinking", action="store_false", help="Nemotron: reasoning off")
    p.add_argument("--no-fallback", action="store_true", help="don't retry the same model on another provider")
    p.add_argument("--allow-sensitive", action="store_true", help="allow attaching files that look like secrets")
    p.add_argument("--list", action="store_true", help="list chat models of the active providers")
    p.add_argument("--latest", action="store_true", help="every family with its variants; * = default pick")
    p.add_argument("--picker", action="store_true", help="JSON for the click-to-pick selector: favorites + other families")
    p.add_argument("--info", action="store_true", help="table with params, context, modalities, speed and descriptions")
    p.add_argument("--bench", action="store_true", help="measure first-token latency and tok/s (uses free requests)")
    p.add_argument("--stale", action="store_true", help=f"with --bench: only unmeasured models or older than {STALE_DAYS} days")
    p.add_argument("--resolve", action="store_true", help="print which model a family resolves to, without calling it")
    p.add_argument("--providers", action="store_true", help="providers, key status and where to put each key")
    p.add_argument("--fav", nargs="?", const="list", choices=["list", "add", "remove"],
                   help="favorites: --fav lists them, --fav add|remove <family> changes them")
    p.add_argument("--refresh", action="store_true", help="ignore the 6 h catalogue cache")
    p.add_argument("--paid", action="store_true", help="OpenRouter: include paid models")
    p.add_argument("--version", action="version", version=f"free-models {VERSION}")
    a = p.parse_args()

    if a.providers:
        for name, cfg in PROVIDERS.items():
            ok = get_key(name)
            print(f"{name:10} {'ACTIVE' if ok else 'no key':7} {cfg['note']}")
            if not ok:
                print(f"{'':10} put {cfg['key']}=... in {key_file(name)}   (get a key: {cfg['url']})")
        return

    provs = [a.provider] if a.provider else active()

    if a.fav:  # needs no provider, except to validate an addition against the live catalogue
        if a.fav == "list":
            print("\n".join(load_favorites()))
        else:
            cats = live_catalogs(provs) if a.fav == "add" and provs else {}
            print("\n".join(change_favorite(a.fav, a.model or "", cats)))
        return

    if not provs:
        sys.exit(f"No active provider. Add a key in {KEY_DIR} (see --providers).")

    if a.bench:
        run_bench(provs, a.model, a.stale)
    elif a.info:
        if a.refresh:
            for pv in provs:
                catalog(pv, refresh=True, paid=a.paid)
            meta_index(refresh=True)
        print_info(provs, a.model)
    elif a.list:
        for pv in provs:
            for i in catalog(pv, a.refresh, a.paid):
                if (not a.model or a.model.lower() in i.lower()) and (a.model or not NON_CHAT.search(i)):
                    print(f"{pv:10} {i}")
    elif a.picker:
        print(json.dumps(build_picker(live_catalogs(provs, a.refresh, a.paid)), ensure_ascii=False))
    elif a.latest:
        for pv in provs:
            ids = ordered(pv, live_catalogs([pv], a.refresh, a.paid)[pv])
            print(f"== {pv} ==")
            shown = set()
            for fam in KNOWN_FAMILIES:
                ms = [i for i in ids if fam in i.lower() and i not in shown]
                if ms:
                    shown.update(ms)
                    default = (best(fam, {pv: ms}) or (pv, ms[0]))[1]
                    print(f"{fam}  (default: {default})")
                    for i in ms:
                        print(f"    {'*' if i == default else ' '} {i}")
            rest = [i for i in ids if i not in shown]
            if rest:
                print("other: " + ", ".join(rest))
    elif a.model and a.resolve:
        pv, mid = pick(a.model, provs, a.refresh, a.paid, bool(a.image))
        print(f"{pv}/{mid}")
    elif a.model and (a.prompt is not None or a.file):
        prompt = build_prompt(a.prompt, a.file, a.allow_sensitive)
        for round_ in range(3):  # a 404 marks the model unavailable; resolve the family again
            cats = live_catalogs(provs, a.refresh and not round_, a.paid)
            found = best(a.model, cats, bool(a.image))
            if not found:
                sys.exit(f"No working model on {', '.join(provs)} matches '{a.model}'. Try --info.")
            if round_:
                warn(f"[fallback] next best match for '{a.model}': {found[0]}/{found[1]}")
            attempts = [found] + ([] if a.no_fallback or a.provider else equivalents(*found, cats))
            try:
                ask(attempts, prompt, a.image, a.system, a.max_tokens, a.temperature, a.thinking)
                return
            except AllUnavailable:
                if a.no_fallback or found[1] == a.model:  # exact ID or fallback disabled: stop here
                    sys.exit(f"{found[0]}/{found[1]} is not available (404 or no free quota).")
        sys.exit("Too many unavailable models in a row; run --bench to refresh availability.")
    else:
        p.error("give a model and a prompt (or --file), or use --info / --latest / --providers")


if __name__ == "__main__":
    main()
