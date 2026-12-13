"""AI steps (classify / extract / summarize / draft) behind an OpenAI-compatible provider interface.

The default MockProvider is deterministic and offline. The OpenAI-compatible provider falls back to the mock when
the call fails, and the step output records fallback=True so the run timeline is honest about it.
"""
from __future__ import annotations

import json
import re

import httpx

from ..config import Settings

AMOUNT = re.compile(r"(?:\$|USD\s?|CAD\s?)\s?([0-9][0-9,]*(?:\.[0-9]{1,2})?)")
INVOICE = re.compile(r"\b(INV-[A-Z0-9-]+)\b|invoice\s*(?:#|no\.?|number)\s*([A-Z0-9-]{2,})", re.I)
DATE = re.compile(r"\b(20\d\d-\d\d-\d\d)\b")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
KEYWORDS = {
    "billing": ["invoice", "refund", "charge", "payment", "billing", "price"],
    "technical": ["error", "bug", "crash", "login", "password", "outage", "broken", "api"],
    "sales": ["demo", "pricing", "quote", "buy", "trial", "enterprise", "seats"],
    "urgent": ["urgent", "asap", "immediately", "down", "critical"],
    "legal": ["contract", "liability", "indemn", "terminate", "nda", "clause"],
}


def estimate_tokens(text: str) -> int:
    return max(1, len(text) // 4)


class MockProvider:
    name = "mock"

    def run(self, task: str, text: str, cfg: dict) -> dict:
        low = text.lower()
        if task == "classify":
            labels = cfg.get("labels") or list(KEYWORDS)
            scores = {lab: sum(low.count(k) for k in KEYWORDS.get(lab, [lab.lower()])) for lab in labels}
            best = max(labels, key=lambda lab: (scores[lab], -labels.index(lab)))
            total = sum(scores.values())
            label = best if scores[best] > 0 else (cfg.get("fallback_label") or labels[-1])
            conf = round(0.55 + 0.4 * scores[best] / total, 2) if total else 0.5
            return {"label": label, "confidence": conf, "scores": scores}
        if task == "extract":
            fields = cfg.get("fields") or ["amount", "invoice_number", "date", "email"]
            found = {"amount": (lambda m: float(m.group(1).replace(",", "")) if m else None)(AMOUNT.search(text)),
                     "invoice_number": (lambda m: (m.group(1) or m.group(2)) if m else None)(INVOICE.search(text)),
                     "date": (lambda m: m.group(1) if m else None)(DATE.search(text)),
                     "email": (lambda m: m.group(0) if m else None)(EMAIL.search(text))}
            out = {f: found.get(f) for f in fields}
            out["missing"] = [f for f in fields if out[f] is None]
            return out
        if task == "summarize":
            sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text.strip()) if s.strip()]
            n = int(cfg.get("max_sentences", 2))
            return {"summary": " ".join(sentences[:n]) or text[:200], "sentences_in": len(sentences)}
        if task == "draft":
            tone = cfg.get("tone", "friendly")
            first = text.strip().split("\n")[0][:160]
            return {"draft": f"Hello,\n\nThanks for reaching out about: \"{first}\". Our team has logged this and will "
                             f"follow up within one business day.\n\nBest regards,\nOperations team", "tone": tone}
        raise ValueError(f"unknown AI task {task}")


class OpenAICompatibleProvider:
    name = "openai_compatible"

    def __init__(self, settings: Settings, transport: httpx.BaseTransport | None = None):
        self.s, self.transport = settings, transport

    def run(self, task: str, text: str, cfg: dict) -> dict:
        if not self.s.ai_api_key:
            raise ValueError("AI_API_KEY is not set")
        instructions = {"classify": f"Classify into one of {cfg.get('labels')}. JSON: {{\"label\": str, \"confidence\": number}}",
                        "extract": f"Extract fields {cfg.get('fields')}. JSON object with those keys (null if absent).",
                        "summarize": "Summarize in at most 2 sentences. JSON: {\"summary\": str}",
                        "draft": f"Draft a short {cfg.get('tone', 'friendly')} reply. JSON: {{\"draft\": str}}"}[task]
        with httpx.Client(timeout=self.s.ai_timeout_s, transport=self.transport) as c:
            r = c.post(f"{self.s.ai_base_url.rstrip('/')}/chat/completions",
                       headers={"Authorization": f"Bearer {self.s.ai_api_key.get_secret_value()}"},
                       json={"model": self.s.ai_model, "temperature": 0, "response_format": {"type": "json_object"},
                             "messages": [{"role": "system", "content": "You are a workflow automation step. " + instructions},
                                          {"role": "user", "content": text}]})
            r.raise_for_status()
            out = json.loads(r.json()["choices"][0]["message"]["content"])
            if not isinstance(out, dict):
                raise ValueError("provider did not return a JSON object")
            return out


def run_ai(settings: Settings, task: str, text: str, cfg: dict, transport: httpx.BaseTransport | None = None) -> dict:
    text = (text or "")[: settings.ai_max_input_chars]
    tokens = estimate_tokens(text) + 150
    mock = MockProvider()
    if settings.ai_provider == "openai_compatible":
        try:
            out = OpenAICompatibleProvider(settings, transport).run(task, text, cfg)
            return {**out, "_provider": "openai_compatible", "_fallback": False, "_tokens": tokens}
        except (httpx.HTTPError, KeyError, IndexError, TypeError, ValueError):
            return {**mock.run(task, text, cfg), "_provider": "mock", "_fallback": True, "_tokens": tokens}
    return {**mock.run(task, text, cfg), "_provider": "mock", "_fallback": False, "_tokens": tokens}
