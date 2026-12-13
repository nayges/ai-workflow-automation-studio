import httpx
import pytest

from app.config import Settings
from app.services import ai, expr
from app.services.pii import mask, mask_text

CTX = {"trigger": {"amount": 3000, "tags": ["a", "b"], "name": "Ada"}, "steps": {"c": {"label": "urgent"}}}


@pytest.mark.parametrize("e,expected", [
    ("trigger.amount > 2500", True), ("trigger.amount * 2 - 1000", 5000), ("steps.c.label == 'urgent' and true", True),
    ("'a' in trigger.tags", True), ("not (trigger.amount < 10)", True), ("len(trigger.tags)", 2),
    ("upper(trigger.name)", "ADA"), ("contains(trigger.name, 'd')", True), ("default(trigger.missing, 7)", 7),
    ("trigger['amount'] % 7", 3000 % 7), ("'big' if trigger.amount > 10 else 'small'", "big"), ("[1, 2][0]", 1),
    ("null", None), ("-trigger.amount", -3000), ("1 < 2 < 3", True), ("trigger.amount / 4", 750), ("false or 0", 0), ("null or 5", 5), ("1 and 0", 0),
])
def test_expressions(e, expected):
    assert expr.evaluate(e, CTX) == expected


@pytest.mark.parametrize("bad", ["__import__('os')", "trigger.__class__", "(lambda: 1)()", "[x for x in [1]]", "",
                                 "x" * 600, "1 +", "open('f')", "trigger.amount + 'x'", "1 / 0", "int('x')", "{'a': 1}",
                                 "trigger.name < 3"])
def test_expressions_reject_unsafe_or_broken(bad):
    with pytest.raises(expr.ExprError):
        expr.evaluate(bad, CTX)


def test_render_template():
    assert expr.render("Hi {{ trigger.name }}! {{ steps.nope.x }} {{ 1 + }}", CTX) == "Hi Ada!  "


def test_pii_masking():
    t = mask_text("Mail jane.doe@acme.example or call 416-555-0199, card 4111 1111 1111 1111, SSN 123-45-6789")
    assert "jane.doe" not in t and "j***@acme.example" in t
    assert "0199" in t and "416-555" not in t
    assert "**** **** **** 1111" in t and "123-45" not in t
    assert mask({"password": "x", "nested": [{"email": "a@b.example"}], "n": 5}) == {"password": "[redacted]", "nested": [{"email": "a***@b.example"}], "n": 5}


def test_mock_ai_tasks_are_deterministic():
    m = ai.MockProvider()
    c = m.run("classify", "Urgent: the API is down", {"labels": ["urgent", "billing"]})
    assert c["label"] == "urgent" and c == m.run("classify", "Urgent: the API is down", {"labels": ["urgent", "billing"]})
    assert m.run("classify", "hello", {"labels": ["billing"], "fallback_label": "other"})["label"] == "other"
    x = m.run("extract", "Invoice INV-77 total $1,250.50 on 2026-12-01 from ap@v.example", {})
    assert x["amount"] == 1250.5 and x["invoice_number"] == "INV-77"
    assert m.run("extract", "invoice # A-99", {"fields": ["invoice_number"]})["invoice_number"] == "A-99"
    assert x["date"] == "2026-12-01" and x["missing"] == []
    assert m.run("summarize", "One. Two. Three.", {"max_sentences": 1})["summary"] == "One."
    assert "Thanks" in m.run("draft", "My order", {})["draft"]
    with pytest.raises(ValueError):
        m.run("nope", "x", {})


def _settings(**kw):
    return Settings(ai_provider="openai_compatible", ai_api_key="sk-test-not-real", **kw)


def test_openai_compatible_provider_and_fallback():
    def ok(req: httpx.Request):
        assert req.headers["Authorization"] == "Bearer sk-test-not-real"
        return httpx.Response(200, json={"choices": [{"message": {"content": '{"label": "billing", "confidence": 0.9}'}}]})
    out = ai.run_ai(_settings(), "classify", "refund please", {"labels": ["billing"]}, httpx.MockTransport(ok))
    assert out["label"] == "billing" and out["_provider"] == "openai_compatible" and not out["_fallback"]
    bad = httpx.MockTransport(lambda r: httpx.Response(500))
    out = ai.run_ai(_settings(), "summarize", "A. B.", {}, bad)
    assert out["_fallback"] and out["_provider"] == "mock"
    notjson = httpx.MockTransport(lambda r: httpx.Response(200, json={"choices": [{"message": {"content": "[1]"}}]}))
    assert ai.run_ai(_settings(), "draft", "x", {}, notjson)["_fallback"]
    nokey = Settings(ai_provider="openai_compatible")
    assert ai.run_ai(nokey, "extract", "x", {"fields": ["amount"]})["_fallback"]
