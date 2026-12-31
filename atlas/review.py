"""Source evidence for request sites, route declarations and similar bodies."""

import ast
import hashlib
import re
from collections import defaultdict

from . import polyglot as poly

VERBS = {"get", "post", "put", "delete", "patch", "head", "options"}
JS = {"javascript", "typescript", "tsx"}


def literal(node):
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    if (
        node is not None
        and getattr(node, "type", None) in {"string", "template_string"}
        and not any(
            c.type in ("escape_sequence", "template_substitution") for c in node.named_children
        )
    ):
        return node.text.decode()[1:-1]
    return None


def sql(value):
    return isinstance(value, str) and re.match(
        r"(?is)^\s*(select|with|insert\s+into|delete\s+from|update|create\s+table)\b", value
    )


def python_sites(tree, emit):
    def visit(n, owner=None):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            owner = (n.name, n.lineno)
            for d in n.decorator_list:
                if not isinstance(d, ast.Call) or not isinstance(d.func, ast.Attribute):
                    continue
                method = d.func.attr
                if method not in VERBS | {"route", "api_route"}:
                    continue
                kw = {k.arg: k.value for k in d.keywords}
                path = literal(d.args[0] if d.args else kw.get("path", kw.get("rule")))
                methods = [method] if method in VERBS else ["get"]
                if "methods" in kw:
                    methods = [literal(m) for m in getattr(kw["methods"], "elts", [])] or [None]
                for verb in methods:
                    emit("route", d.lineno, owner, path, verb)
        elif isinstance(n, (ast.ClassDef, ast.Lambda)):
            owner = None
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute):
            name = n.func.attr
            receiver = n.func.value.id if isinstance(n.func.value, ast.Name) else None
            value = (
                literal(n.args[0])
                if n.args
                else literal(next((k.value for k in n.keywords if k.arg == "url"), None))
            )
            if name in VERBS and receiver in {"requests", "httpx"}:
                emit("request", n.lineno, owner, value, name)
            if name in {"execute", "executemany", "executescript"} and sql(value):
                emit("query", n.lineno, owner, value, None)
        for c in ast.iter_child_nodes(n):
            visit(c, owner)

    visit(tree)


def js_sites(root, emit):
    def visit(n, owner=None):
        if n.is_error:
            return
        if n.type in {
            "function_declaration",
            "method_definition",
            "arrow_function",
            "function_expression",
        }:
            owner = (poly.read(poly.field(n, "name")), n.start_byte + 1)
        if n.type == "call_expression" and not n.has_error:
            name = poly.read(poly.field(n, "function"))
            params = poly.field(n, "arguments")
            args = [a for a in params.named_children if a.type != "comment"] if params else []
            if args:
                value = literal(args[0])
                line = n.start_point.row + 1
                obj, _, verb = name.rpartition(".")
                if (
                    obj in {"app", "router", "server", "fastify"}
                    and verb in VERBS
                    and len(args) > 1
                ):
                    handler = args[-1]
                    inline = handler.type in {"arrow_function", "function_expression"}
                    emit(
                        "route", line, ("", handler.start_byte + 1) if inline else None, value, verb
                    )
                elif obj == "axios" and verb in VERBS:
                    emit("request", line, owner, value, verb)
                elif name in {"fetch", "window.fetch", "globalThis.fetch"}:
                    method = "get"
                    if len(args) > 1:
                        options = args[1]
                        if options.type != "object":
                            method = None
                        for pair in options.named_children:
                            if pair.type == "comment":
                                continue
                            if (
                                pair.type != "pair"
                                or getattr(poly.field(pair, "key"), "type", "")
                                == "computed_property_name"
                            ):
                                method = None
                            elif poly.read(poly.field(pair, "key")).strip("'\"") == "method":
                                method = literal(poly.field(pair, "value"))
                    emit("request", line, owner, value, method)
                elif verb in {"execute", "query"} and sql(value):
                    emit("query", line, owner, value, None)
        for child in n.named_children:
            visit(child, owner)

    visit(root)


def fingerprint(tokens):
    # Keep operator, property and literal values. Only identifiers are alpha-renamed.
    names = {}
    digest = hashlib.sha256()
    count = 0
    for kind, value in tokens:
        if kind == "id":
            value = str(names.setdefault(value, len(names)))
        digest.update(repr((kind, value)).encode("utf-8", "backslashreplace"))
        count += 1
    return digest.digest() if count >= 16 else None


def python_tokens(n):
    yield "node", type(n).__name__
    for key, value in ast.iter_fields(n):
        if isinstance(value, ast.AST):
            yield from python_tokens(value)
        elif isinstance(value, list):
            yield "field", key
            for part in value:
                if isinstance(part, ast.AST):
                    yield from python_tokens(part)
                else:
                    yield "value", part
        elif key != "type_comment":
            yield "id" if key in ("id", "arg") else key, value


def tree_tokens(n):
    if "comment" in n.type:
        return
    if not n.child_count:
        yield ("id" if n.type == "identifier" else n.type), n.text
    else:
        yield "node", n.type
        for part in n.children:
            yield from tree_tokens(part)
        yield "end", n.type


def review(trees, roots, languages):
    sites = []
    groups = defaultdict(list)
    clipped = False
    budget = 800_000

    def emit(kind, line, owner, value, method):
        nonlocal clipped
        if len(sites) >= 3000:
            clipped = True
            return
        if value and len(value) > 500:
            value = value[:490] + "…" if kind == "query" else None
        scope = None
        if isinstance(owner, tuple):
            owner, scope = owner
        sites.append(
            {
                "kind": kind,
                "line": line,
                "owner": owner,
                "scope": scope,
                "file": path,
                "value": value,
                "method": (method or "?").upper()[:16],
            }
        )

    def group(lang, label, line, end, tokens):
        nonlocal budget, clipped
        budget -= max(1, end - line + 1)
        if budget < 0:
            clipped = True
            return
        key = fingerprint(tokens)
        if key:
            groups[lang, key].append({"label": label, "file": path, "line": line, "end": end})

    for path, tree in trees.items():
        python_sites(tree, emit)
        for n in ast.walk(tree):
            if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
                body = n.body
                if ast.get_docstring(n) is not None:
                    body = body[1:]
                group(
                    "python",
                    n.name,
                    n.lineno,
                    n.end_lineno,
                    (t for stmt in body for t in python_tokens(stmt)),
                )
    for path, root in roots.items():
        lang = languages[path]
        if lang in JS:
            js_sites(root, emit)
        for n, info in poly.index(root, path, lang):
            if info["kind"] not in {"function", "method"} or n.has_error:
                continue
            body = poly.field(n, "body")
            if body is None and n.type == "variable_declarator":
                val = poly.field(n, "value")
                if val is not None:
                    body = poly.field(val, "body")
            if body is not None:
                group(lang, info["label"], info["line"], info["end"], tree_tokens(body))
    return {
        "sites": sites,
        "duplicates": [v for v in groups.values() if len(v) > 1],
        "clipped": clipped,
    }
