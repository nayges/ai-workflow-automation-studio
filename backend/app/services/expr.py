"""A tiny, safe expression language for conditions and transforms.

Python-like syntax parsed with ast and evaluated by a whitelist interpreter: literals, names/paths into the run
context (trigger.amount, steps.classify.output.label), comparisons, and/or/not, + - * / %, 'in', subscripts and a
few pure functions. No attribute access to Python objects, no calls except the whitelist, no loops, no imports.
"""
from __future__ import annotations

import ast
import re
from typing import Any

MAX_LEN = 500
FUNCS = {"len": len, "lower": lambda s: str(s).lower(), "upper": lambda s: str(s).upper(), "str": str,
         "int": int, "float": float, "round": round, "abs": abs, "min": min, "max": max,
         "contains": lambda a, b: str(b).lower() in str(a).lower(), "default": lambda a, b: b if a is None else a}
TEMPLATE = re.compile(r"\{\{\s*([^}]+?)\s*\}\}")


class ExprError(ValueError):
    pass


def _get(obj: Any, key: Any) -> Any:
    if isinstance(obj, dict):
        return obj.get(key)
    if isinstance(obj, list) and isinstance(key, int) and -len(obj) <= key < len(obj):
        return obj[key]
    return None


def _ev(n: ast.AST, ctx: dict) -> Any:
    if isinstance(n, ast.Expression):
        return _ev(n.body, ctx)
    if isinstance(n, ast.Constant) and isinstance(n.value, (str, int, float, bool, type(None))):
        return n.value
    if isinstance(n, ast.Name):
        if n.id in ("true", "false", "null"):
            return {"true": True, "false": False, "null": None}[n.id]
        return ctx.get(n.id)
    if isinstance(n, ast.Attribute):
        return _get(_ev(n.value, ctx), n.attr)
    if isinstance(n, ast.Subscript):
        return _get(_ev(n.value, ctx), _ev(n.slice, ctx))
    if isinstance(n, (ast.List, ast.Tuple)):
        return [_ev(e, ctx) for e in n.elts]
    if isinstance(n, ast.BoolOp):
        val = None
        for v in n.values:  # short-circuit with Python semantics: returns the deciding operand
            val = _ev(v, ctx)
            if isinstance(n.op, ast.And) and not val:
                return val
            if isinstance(n.op, ast.Or) and val:
                return val
        return val
    if isinstance(n, ast.UnaryOp):
        v = _ev(n.operand, ctx)
        if isinstance(n.op, ast.Not):
            return not v
        if isinstance(n.op, ast.USub):
            return -v
    if isinstance(n, ast.BinOp):
        a, b = _ev(n.left, ctx), _ev(n.right, ctx)
        ops = {ast.Add: lambda: a + b, ast.Sub: lambda: a - b, ast.Mult: lambda: a * b, ast.Div: lambda: a / b,
               ast.Mod: lambda: a % b}
        if type(n.op) in ops:
            try:
                return ops[type(n.op)]()
            except (TypeError, ZeroDivisionError) as exc:
                raise ExprError(f"cannot evaluate: {exc}") from exc
    if isinstance(n, ast.Compare):
        left = _ev(n.left, ctx)
        for op, comp in zip(n.ops, n.comparators):
            right = _ev(comp, ctx)
            try:
                ok = {ast.Eq: lambda: left == right, ast.NotEq: lambda: left != right, ast.Lt: lambda: left < right,
                      ast.LtE: lambda: left <= right, ast.Gt: lambda: left > right, ast.GtE: lambda: left >= right,
                      ast.In: lambda: left in right, ast.NotIn: lambda: left not in right}[type(op)]()
            except (TypeError, KeyError) as exc:
                raise ExprError(f"cannot compare: {exc}") from exc
            if not ok:
                return False
            left = right
        return True
    if isinstance(n, ast.IfExp):
        return _ev(n.body, ctx) if _ev(n.test, ctx) else _ev(n.orelse, ctx)
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in FUNCS and not n.keywords:
        try:
            return FUNCS[n.func.id](*[_ev(a, ctx) for a in n.args])
        except (TypeError, ValueError) as exc:
            raise ExprError(f"{n.func.id}(): {exc}") from exc
    raise ExprError(f"unsupported syntax: {type(n).__name__}")


def compile_check(expression: str) -> ast.Expression:
    if not isinstance(expression, str) or not expression.strip():
        raise ExprError("expression is empty")
    if len(expression) > MAX_LEN:
        raise ExprError(f"expression longer than {MAX_LEN} characters")
    try:
        tree = ast.parse(expression.strip(), mode="eval")
    except SyntaxError as exc:
        raise ExprError(f"syntax error: {exc.msg}") from exc
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and node.attr.startswith("_"):
            raise ExprError("private names are not allowed")
        if isinstance(node, (ast.Lambda, ast.ListComp, ast.DictComp, ast.SetComp, ast.GeneratorExp, ast.NamedExpr,
                             ast.Await, ast.Starred)):
            raise ExprError(f"unsupported syntax: {type(node).__name__}")
    return tree


def evaluate(expression: str, ctx: dict) -> Any:
    return _ev(compile_check(expression), ctx)


def render(template: str, ctx: dict) -> str:
    """Replace {{ expression }} placeholders (used by notify and HTTP bodies)."""
    def sub(m: re.Match) -> str:
        try:
            v = evaluate(m.group(1), ctx)
        except ExprError:
            return ""
        return "" if v is None else str(v)
    return TEMPLATE.sub(sub, template or "")
