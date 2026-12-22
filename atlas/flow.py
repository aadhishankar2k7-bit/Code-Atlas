"""Statement-level Python control flow, built solely from syntax.

Each suite returns its unfinished edges grouped by the reason control left it.
Only ordinary fallthrough reaches the next statement. Loops consume their own
breaks and continues, while a finally suite may override a pending exit.
"""

from __future__ import annotations

import ast
from typing import NamedTuple


class _Tail(NamedTuple):
    source: str
    kind: str = "next"
    label: str = ""


_Paths = dict[str, list[_Tail]]
_Scope = ast.Module | ast.FunctionDef | ast.AsyncFunctionDef
_Loop = ast.For | ast.AsyncFor | ast.While
_TRY = (ast.Try, ast.TryStar) if hasattr(ast, "TryStar") else (ast.Try,)


def _merge(dest: _Paths, other: _Paths) -> _Paths:
    for reason, tails in other.items():
        if tails:
            dest.setdefault(reason, []).extend(tails)
    return dest


def _truth(expr: ast.expr) -> bool | None:
    """Recognize literal tests without evaluating user expressions."""
    negate = False
    while isinstance(expr, ast.UnaryOp) and isinstance(expr.op, ast.Not):
        negate = not negate
        expr = expr.operand
    if isinstance(expr, ast.Constant):
        return bool(expr.value) != negate
    if isinstance(expr, (ast.Tuple, ast.List, ast.Set)) and not any(
        isinstance(item, ast.Starred) for item in expr.elts
    ):
        return bool(expr.elts) != negate
    if isinstance(expr, ast.Dict) and None not in expr.keys:
        return bool(expr.keys) != negate
    return None


def _irrefutable(pattern: ast.pattern) -> bool:
    if isinstance(pattern, ast.MatchAs):
        return pattern.pattern is None or _irrefutable(pattern.pattern)
    if isinstance(pattern, ast.MatchOr):
        return any(map(_irrefutable, pattern.patterns))
    return False


class _ExpansionLimit(Exception):
    """Stop pathological growth from nested, branching finally suites."""


class _Flow:
    def __init__(self, scope: _Scope, path: str, source: str):
        self.path = path
        self.scope = scope
        self.prefix = f"flow:{path}:{getattr(scope, 'lineno', 0)}:"
        self.start = getattr(scope, "lineno", 1)
        self.end = scope.body[-1].end_lineno if scope.body else self.start
        self.lines = source.replace("\r\n", "\n").replace("\r", "\n").encode().split(b"\n")
        self.nodes: list[dict] = []
        self.edges: list[dict] = []
        self.warnings: list[str] = []
        self.limit = 8 * sum(1 for _ in ast.walk(scope)) + 32

    def text(self, obj: ast.AST) -> str:
        # AST columns are UTF-8 byte offsets. Reuse the split source instead
        # of splitting the entire file again for each statement.
        first, last = obj.lineno - 1, obj.end_lineno - 1
        parts = []
        length = 0
        for i in range(first, last + 1):
            start = obj.col_offset if i == first else 0
            end = obj.end_col_offset if i == last else None
            part = self.lines[i][start:end].decode().strip()
            if part:
                length += len(part)
                parts.append(part)
            if length >= 90:
                break
        return " ".join(parts)

    def node(self, incoming, kind, label, line, end=None, detail="") -> str:
        if len(self.nodes) >= self.limit:
            raise _ExpansionLimit
        uid = f"{self.prefix}{len(self.nodes)}"
        node = {
            "id": uid,
            "kind": kind,
            "label": label if len(label) <= 74 else label[:73] + "…",
            "file": self.path,
            "line": line,
            "end": end or line,
        }
        if detail:
            node["detail"] = detail
        self.nodes.append(node)
        self.connect(incoming, uid)
        return uid

    def connect(self, tails: list[_Tail], target: str):
        for tail in tails:
            edge = {"source": tail.source, "target": target, "kind": tail.kind}
            if tail.label:
                edge["label"] = tail.label
            self.edges.append(edge)

    def suite(self, statements: list[ast.stmt], incoming: list[_Tail]) -> _Paths:
        paths = {"next": incoming}
        for stmt in statements:
            entering = paths.pop("next", [])
            if not entering:
                break  # No fallthrough from the preceding statement.
            _merge(paths, self.statement(stmt, entering))
        return paths

    def statement(self, stmt: ast.stmt, incoming: list[_Tail]) -> _Paths:
        line, end = stmt.lineno, stmt.end_lineno
        if isinstance(stmt, ast.If):
            keyword = "elif" if self.lines[line - 1].lstrip().startswith(b"elif") else "if"
            test = self.node(
                incoming,
                "condition",
                f"{keyword} {self.text(stmt.test)}",
                line,
                stmt.test.end_lineno,
            )
            truth = _truth(stmt.test)
            yes = [] if truth is False else [_Tail(test, "true", "True")]
            no = [] if truth is True else [_Tail(test, "false", "False")]
            return _merge(self.suite(stmt.body, yes), self.suite(stmt.orelse, no))

        if isinstance(stmt, (ast.For, ast.AsyncFor, ast.While)):
            return self.loop(stmt, incoming)
        if isinstance(stmt, ast.Match):
            return self.match_cases(stmt, incoming)
        if isinstance(stmt, _TRY):
            return self.try_block(stmt, incoming)
        if isinstance(stmt, (ast.With, ast.AsyncWith)):
            return self.with_block(stmt, incoming)
        if isinstance(stmt, ast.Assert):
            test = self.node(
                incoming, "condition", self.text(stmt), line, end, "Assumes assertions are enabled."
            )
            truth = _truth(stmt.test)
            paths = {}
            if truth is not False:
                paths["next"] = [_Tail(test, "true", "True")]
            if truth is not True:
                paths["raise"] = [_Tail(test, "false", "False")]
            return paths

        if isinstance(stmt, (ast.Break, ast.Continue, ast.Return, ast.Raise)):
            reason = type(stmt).__name__.lower()
            uid = self.node(incoming, reason, self.text(stmt), line, end)
            return {reason: [_Tail(uid, reason, reason.title())]}

        if isinstance(stmt, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            # The nested function body is a separate scope, not a call.
            keyword = "class" if isinstance(stmt, ast.ClassDef) else "def"
            if isinstance(stmt, ast.AsyncFunctionDef):
                keyword = "async def"
            uid = self.node(
                incoming,
                "statement",
                f"{keyword} {stmt.name}",
                line,
                end,
                "Definition. Its body is not expanded in this scope.",
            )
        else:
            uid = self.node(incoming, "statement", self.text(stmt), line, end)
        return {"next": [_Tail(uid)]}

    def loop(self, stmt: _Loop, incoming: list[_Tail]) -> _Paths:
        nonempty = False
        if isinstance(stmt, ast.While):
            end = stmt.test.end_lineno
            label = f"while {self.text(stmt.test)}"
            enter, leave = ("true", "True"), ("false", "False")
            test = _truth(stmt.test)
            can_iterate, can_finish = test is not False, test is not True
        else:
            end = stmt.iter.end_lineno
            keyword = "async for" if isinstance(stmt, ast.AsyncFor) else "for"
            label = f"{keyword} {self.text(stmt.target)} in {self.text(stmt.iter)}"
            enter, leave = ("iterate", "Next"), ("done", "Done")
            can_iterate = can_finish = True
            if isinstance(stmt.iter, (ast.List, ast.Tuple, ast.Set, ast.Dict, ast.Constant)):
                if isinstance(stmt, ast.AsyncFor) or (
                    isinstance(stmt.iter, ast.Constant)
                    and not isinstance(stmt.iter.value, (str, bytes))
                ):
                    self.node(
                        incoming,
                        "unresolved",
                        label,
                        stmt.lineno,
                        end,
                        "This literal does not implement the required iteration protocol.",
                    )
                    return {}
                literal = _truth(stmt.iter)
                can_iterate, nonempty = literal is not False, literal is True

        head = self.node(incoming, "loop", label, stmt.lineno, end)
        paths = self.suite(stmt.body, [_Tail(head, *enter)] if can_iterate else [])
        if nonempty and not (paths.get("next") or paths.get("continue")):
            # The first iteration is guaranteed to jump out before exhaustion.
            can_finish = False
        self.connect(paths.pop("continue", []), head)
        for tail in paths.pop("next", []):
            self.connect([_Tail(tail.source, "back", tail.label or "Back")], head)

        # A break skips this loop's else, even for nested loops. Jumps in
        # the else belong to the enclosing loop, not this one.
        breaks = paths.pop("break", [])
        if can_finish:
            _merge(paths, self.suite(stmt.orelse, [_Tail(head, *leave)]))
        return _merge(paths, {"next": breaks})

    def match_cases(self, stmt: ast.Match, incoming: list[_Tail]) -> _Paths:
        subject = self.node(
            incoming,
            "statement",
            f"match {self.text(stmt.subject)}",
            stmt.lineno,
            stmt.subject.end_lineno,
        )
        candidates = [_Tail(subject)]
        paths = {}
        for case in stmt.cases:
            if not candidates:
                break
            pattern, guard = case.pattern, case.guard
            label = f"case {self.text(pattern)}"
            if guard:
                label += f" if {self.text(guard)}"
            test = self.node(
                candidates, "condition", label, pattern.lineno, (guard or pattern).end_lineno
            )
            truth = _truth(guard) if guard else True
            if truth is not False:
                _merge(paths, self.suite(case.body, [_Tail(test, "true", "Match")]))
            if truth is True and _irrefutable(pattern):
                candidates = []
            else:
                candidates = [_Tail(test, "false", "Miss")]
        return _merge(paths, {"next": candidates})

    def with_block(self, stmt, incoming: list[_Tail]) -> _Paths:
        items = [self.text(item.context_expr) for item in stmt.items]
        keyword = "async with" if isinstance(stmt, ast.AsyncWith) else "with"
        start = self.node(
            incoming,
            "statement",
            f"{keyword} {', '.join(items)}",
            stmt.lineno,
            stmt.items[-1].context_expr.end_lineno,
        )
        paths = self.suite(stmt.body, [_Tail(start)])
        if raised := paths.pop("raise", []):
            test = self.node(
                raised,
                "unresolved",
                "Exception suppressed?",
                stmt.lineno,
                detail="The context manager decides this at runtime.",
            )
            _merge(
                paths, {"next": [_Tail(test, "true", "Yes")], "raise": [_Tail(test, "false", "No")]}
            )
        return paths

    def try_block(self, stmt, incoming: list[_Tail]) -> _Paths:
        start = self.node(incoming, "statement", "try", stmt.lineno)
        paths = self.suite(stmt.body, [_Tail(start)])
        normal = paths.pop("next", [])
        if stmt.handlers:
            self.warnings.append(
                f"Line {stmt.lineno} only routes explicit raises and failed assertions. "
                "Implicit exceptions have no incoming edges."
            )
            star = type(stmt).__name__ == "TryStar"
            pending = paths.pop("raise", [])
            if star:
                self.warnings.append("Exception group splitting is unresolved.")
                if pending:
                    self.node(pending, "unresolved", "Group dispatch", stmt.lineno)
                pending = []
            for handler in stmt.handlers:
                label = "except*" if star else "except"
                if handler.type:
                    label += f" {self.text(handler.type)}"
                uid = self.node(
                    pending,
                    "unresolved",
                    label,
                    handler.lineno,
                    handler.type.end_lineno if handler.type else handler.lineno,
                    "Exception type matching is resolved at runtime.",
                )
                match = _Tail(uid, "true", "Match")
                _merge(paths, self.suite(handler.body, [match]))
                pending = [_Tail(uid, "false", "Miss")] if handler.type and not star else []
            _merge(paths, {"raise": pending})

        _merge(paths, self.suite(stmt.orelse, normal))
        if not stmt.finalbody:
            return paths

        # Separate copies keep pending return/break/raise paths from leaking
        # into an ordinary continuation. A new jump in finally supersedes
        # the one that brought us here.
        completed = {}
        for reason, tails in paths.items():
            cleanup = self.suite(stmt.finalbody, tails)
            resumed = cleanup.pop("next", [])
            if reason != "next":
                resumed = [_Tail(t.source, reason, t.label or reason.title()) for t in resumed]
            _merge(completed, {reason: resumed})
            _merge(completed, cleanup)
        return completed

    def build(self):
        name = "Module" if isinstance(self.scope, ast.Module) else f"{self.scope.name}()"
        body = self.scope.body
        doc = ast.get_docstring(self.scope, clean=False)
        if doc is not None:
            body = body[1:]
        start = self.node([], "entry", name, self.start, detail=(doc or "").strip()[:160])
        paths = self.suite(body, [_Tail(start)])
        if isinstance(self.scope, ast.Module) and paths.get("return"):
            self.node(paths.pop("return"), "unresolved", "Return outside function", self.end)
        if success := paths.get("next", []) + paths.get("return", []):
            self.node(success, "exit", "Exit", self.end)
        if raised := paths.get("raise"):
            self.node(raised, "exit", "Exception", self.end, detail="Uncaught explicit exception.")
        for jump in ("break", "continue"):
            if paths.get(jump):
                self.node(paths[jump], "unresolved", f"{jump.title()} outside loop", self.end)


def build_flow(scope: _Scope, path: str, source: str) -> dict:
    """Return a static control-flow graph for one module or callable."""
    flow = _Flow(scope, path, source)
    try:
        flow.build()
    except _ExpansionLimit:
        flow.warnings.append("Flow truncated due to nested finally expansion.")
    return {
        "nodes": flow.nodes,
        "edges": flow.edges,
        "warnings": list(dict.fromkeys(flow.warnings)),
    }
