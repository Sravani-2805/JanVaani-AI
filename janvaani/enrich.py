"""Ollama (local LLM) turns a raw complaint into a summary, priority, location and a formal letter.

If Ollama is not running, a rule-based fallback produces the same fields so the app never breaks.
"""
import json
import re
import urllib.error
import urllib.request
from datetime import date

from .departments import DEPARTMENTS, PRIORITIES

SYSTEM = ("You help citizens file civic complaints in India. Reply with JSON only, using exactly these keys: "
          '"summary" (one clear sentence), "priority" (one of low, medium, high, critical), '
          '"location" (place mentioned by the citizen, or empty string), '
          '"letter" (a short polite formal complaint letter of 70-110 words, addressed to the department, '
          "ending with a request for action and the citizen's thanks). "
          "Priority is critical only when there is danger to life or safety, high for loss of an essential service "
          "or a health risk, medium for ongoing inconvenience, low for suggestions. Do not invent facts.")

CRITICAL = ("live wire", "sparking", "electric shock", "open manhole", "fire", "accident", "collapsed", "injur",
            "chain snatching", "robbery", "following school", "harass", "outbreak", "ambulance", "oxygen")
HIGH = ("no water", "not coming", "no electricity", "power cut", "outage", "overflow", "sewage", "unsafe",
        "dangerous", "dengue", "contaminated", "dirty water", "pothole", "dark", "bite", "theft")
LOW = ("need", "request", "suggest", "would like", "new bus", "new route")


class OllamaError(RuntimeError):
    pass


def ollama_available(cfg):
    try:
        with urllib.request.urlopen(cfg.ollama_url.rstrip("/") + "/api/tags", timeout=2) as r:
            names = [m.get("name", "") for m in json.loads(r.read().decode()).get("models", [])]
        base = cfg.ollama_model.split(":")[0]
        return any(n == cfg.ollama_model or n.split(":")[0] == base for n in names)
    except Exception:
        return False


def _chat_json(cfg, prompt):
    payload = {"model": cfg.ollama_model, "stream": False, "format": "json", "options": {"temperature": 0.2},
               "messages": [{"role": "system", "content": SYSTEM}, {"role": "user", "content": prompt}]}
    req = urllib.request.Request(cfg.ollama_url.rstrip("/") + "/api/chat", data=json.dumps(payload).encode(),
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=cfg.ollama_timeout) as r:
            content = json.loads(r.read().decode())["message"]["content"]
        return json.loads(content)
    except (urllib.error.URLError, OSError, KeyError, ValueError, TimeoutError) as e:
        raise OllamaError(str(e)) from e


def rule_based(text, category):
    t = text.lower()
    if any(k in t for k in CRITICAL):
        pr = "critical"
    elif any(k in t for k in HIGH) or category in ("safety", "health"):
        pr = "high"
    elif any(k in t for k in LOW):
        pr = "low"
    else:
        pr = "medium"
    m = re.search(r"\b(?:on|near|at|in front of|opposite|behind)\s+((?:the\s+)?[A-Z0-9][\w' -]{2,40}?)(?:[,.]|\s+(?:since|for|is|has|was|and|which)\b|$)", text)
    loc = m.group(1).strip() if m else ""
    first = re.split(r"(?<=[.!?])\s+", text.strip())[0].strip().rstrip(".")
    summary = first[:1].upper() + first[1:] + "."
    d = DEPARTMENTS[category]
    letter = (f"To,\nThe Officer In Charge,\n{d['dept']}\n\nSubject: {d['label']} complaint"
              f"{' - ' + loc if loc else ''}\n\nRespected Sir/Madam,\n\nI would like to bring to your attention the following issue: "
              f"{text.strip().rstrip('.')}.\n\nThis is affecting daily life in our area. I request you to look into the matter "
              f"and take necessary action at the earliest.\n\nThank you.\nYours sincerely,\nA concerned citizen\n{date.today():%d %b %Y}")
    return {"summary": summary, "priority": pr, "location": loc, "letter": letter}


def enrich(cfg, text, category, use_llm=True):
    """Return (fields, source) where source is 'ollama' or 'rules'."""
    base = rule_based(text, category)
    if not use_llm:
        return base, "rules"
    d = DEPARTMENTS[category]
    try:
        data = _chat_json(cfg, f"Department: {d['dept']}\nCategory: {d['label']}\nComplaint: {text}")
    except OllamaError:
        return base, "rules"
    out = dict(base)
    for k in ("summary", "location", "letter"):
        v = data.get(k)
        if isinstance(v, str) and v.strip():
            out[k] = v.strip()
    pr = str(data.get("priority", "")).lower().strip()
    if pr in PRIORITIES:
        out["priority"] = pr
    # a keyword-detected danger is never downgraded by the model
    if base["priority"] == "critical":
        out["priority"] = "critical"
    return out, "ollama"
