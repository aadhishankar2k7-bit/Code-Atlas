"""Lexical data access for one Python scope, using only the parsed AST.

Arrows follow the data. Reading a name sends its value to a statement.
Writing a name sends a binding from a statement to that name. A name node
represents a storage slot, not a value or a claim about which path ran.
"""

from __future__ import annotations

import ast

Scope = ast.Module | ast.FunctionDef | ast.AsyncFunctionDef


def build_data(scope: Scope, path: str, source: str, module: ast.Module | None = None) -> dict:
    return _DataGraph(scope, path, source).build(module)


def _targets(node):
    if isinstance(node, ast.Name):
        yield node
    elif isinstance(node, (ast.List, ast.Tuple)):
        for child in node.elts:
            yield from _targets(child)
    elif isinstance(node, ast.Starred):
        yield from _targets(node.value)


def _module_bindings(module):
    """Index direct declarations without selecting a runtime value or import target."""
    for stmt in module.body:
        if isinstance(stmt, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            yield stmt.name, stmt.lineno, "Module declaration"
        elif isinstance(stmt, (ast.Import, ast.ImportFrom)):
            if isinstance(stmt, ast.ImportFrom) and stmt.module == "__future__":
                continue
            for alias in stmt.names:
                yield alias.asname or alias.name.split(".")[0], alias.lineno, "Module import"
        elif isinstance(stmt, (ast.Assign, ast.AnnAssign)) and stmt.value is not None:
            targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
            for target in targets:
                for name in _targets(target):
                    yield name.id, name.lineno, "Module binding"


class _DataGraph(ast.NodeVisitor):
    def __init__(self, scope: Scope, path: str, source: str):
        self.scope = scope
        self.path = path
        normalized = source.replace("\r\n", "\n").replace("\r", "\n")
        self.lines = normalized.encode("utf-8").split(b"\n")
        self.prefix = f"data:{path}:{getattr(scope, 'lineno', 0)}:"
        self.names: dict[str, dict] = {}
        self.statements: list[dict] = []
        self.edges: dict[tuple[str, str, str], dict] = {}
        self.external: dict[str, str] = {}
        self.shadowed: set[str] = set()
        self.comp_names: dict[str, str] = {}
        self.bound: set[str] = set()
        self.comprehensions = 0
        self.capture = True

    def build(self, module) -> dict:
        if not isinstance(self.scope, ast.Module):
            args = self.scope.args
            positional = [*args.posonlyargs, *args.args]
            for arg in (*positional, args.vararg, *args.kwonlyargs, args.kwarg):
                if arg:
                    key = self._key(arg.arg)
                    self.names[key] = self._node(key, "parameter", arg.arg, arg.lineno)
                    self.names[key]["detail"] = "Function parameter"
                    self.bound.add(key)
        self._block(self.scope.body)
        if module and not isinstance(self.scope, ast.Module):
            self._resolve_module(module)
        # Literal-only returns and conditions belong in Flow. Keep statements
        # that touch a name or contain a dynamic reference in this view.
        linked = {key for source, target, _ in self.edges for key in (source, target)}
        statements = [s for s in self.statements if s["id"] in linked or s.get("references")]
        return {"nodes": [*self.names.values(), *statements], "edges": list(self.edges.values())}

    def _resolve_module(self, module):
        # A nested function could capture an enclosing binding. Avoid crossing
        # that boundary, even if a matching name exists at module level.
        direct = self.scope in module.body
        for stmt in module.body:
            if isinstance(stmt, ast.ClassDef) and self.scope in stmt.body:
                direct = True
                self.shadowed.update(t.name for t in getattr(stmt, "type_params", []))
                break
        if not direct:
            return
        self.shadowed.update(t.name for t in getattr(self.scope, "type_params", []))
        for name, line, detail in _module_bindings(module):
            var = self.names.get(self._key(name))
            if var and var["kind"] == "unresolved" and name not in self.shadowed:
                var.update(kind="variable", line=line, end=line, detail=detail)

    def _node(self, key: str, kind: str, label: str, line: int) -> dict:
        return {
            "id": key,
            "kind": kind,
            "label": label,
            "file": self.path,
            "line": line,
            "end": line,
        }

    def _text(self, node, through=None) -> str:
        # AST columns are UTF-8 byte offsets. Only scan enough for a short label.
        last = through or node
        pieces = []
        for line in range(node.lineno, min(last.end_lineno, node.lineno + 6) + 1):
            start = node.col_offset if line == node.lineno else 0
            end = start + 404
            if line == last.end_lineno:
                end = min(end, last.end_col_offset)
            part = self.lines[line - 1][start:end]
            pieces.append(part.decode("utf-8", errors="ignore").strip())
        label = " ".join(pieces)
        if len(label) > 100 or last.end_lineno > node.lineno + 6:
            return label[:99] + "…"
        return label

    def _start(self, node, kind="statement", through=None, label=None):
        key = f"{self.prefix}s:{node.lineno}:{node.col_offset}"
        self.current = self._node(key, kind, label or self._text(node, through), node.lineno)
        self.current["end"] = (through or node).end_lineno
        self.statements.append(self.current)

    def _reference(self, node, status, label=None):
        ref = {"label": label or self._text(node), "line": node.lineno, "status": status}
        self.current.setdefault("references", []).append(ref)

    def _key(self, name):
        return self.comp_names.get(name, self.prefix + "v:" + name)

    def _access(self, name, node, action):
        key = self._key(name)
        external = self.external.get(name) if name not in self.comp_names else None
        if key not in self.names:
            var = self._node(key, "unresolved", name, node.lineno)
            var["detail"] = external or "No binding found in this scope"
            self.names[key] = var

        var = self.names[key]
        if action != "reads" and not external and name not in self.comp_names:
            self.shadowed.add(name)
        if action == "writes":
            if key in self.bound:
                action = "modifies"
            elif var["kind"] == "unresolved" and not external:
                action = "defines"
                detail = "Comprehension target" if name in self.comp_names else "Local binding"
                var.update(kind="variable", line=node.lineno, end=node.lineno, detail=detail)
            self.bound.add(key)
        elif action == "deletes":
            self.bound.discard(key)

        source, target = self.current["id"], key
        if action == "reads":
            source, target = target, source
        # Repeated reads such as x + x need just one arrow.
        self.edges.setdefault(
            (source, target, action),
            {
                "source": source,
                "target": target,
                "kind": action,
                "label": action,
                "line": node.lineno,
            },
        )

    def _block(self, body):
        for stmt in body:
            if isinstance(stmt, (ast.Pass, ast.Break, ast.Continue)):
                continue
            if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant):
                continue
            self.visit(stmt)

    def _branch(self, body):
        """Isolate assignments that may only occur on one control path."""
        before = self.bound
        self.bound = before.copy()
        self._block(body)
        after, self.bound = self.bound, before
        return after

    def generic_visit(self, node):
        if isinstance(node, ast.stmt):
            self._start(node, "return" if isinstance(node, ast.Return) else "statement")
        super().generic_visit(node)

    def visit_Global(self, node):
        if isinstance(self.scope, ast.Module):
            return
        for name in node.names:
            self.external[name] = "Global binding outside this function"

    def visit_Nonlocal(self, node):
        for name in node.names:
            self.external[name] = "Binding in an enclosing function"
            self.shadowed.add(name)

    def visit_Name(self, node):
        action = {ast.Load: "reads", ast.Store: "writes", ast.Del: "deletes"}[type(node.ctx)]
        self._access(node.id, node, action)

    def visit_Attribute(self, node):
        self._reference(node, "dynamic")
        self.generic_visit(node)

    visit_Subscript = visit_Attribute

    def visit_Call(self, node):
        if isinstance(node.func, ast.Name):
            var = self.names.get(self._key(node.func.id))
            if var and var["kind"] == "parameter":
                self._reference(node.func, "dynamic")
        elif not isinstance(node.func, (ast.Attribute, ast.Subscript)):
            self._reference(node.func, "dynamic")
        self.generic_visit(node)

    def visit_Assign(self, node):
        self._start(node)
        self.visit(node.value)
        for target in node.targets:
            self.visit(target)

    def visit_AnnAssign(self, node):
        if node.value is not None:
            self._start(node)
            self.visit(node.value)
            self.visit(node.target)
        elif isinstance(node.target, ast.Name):
            self.shadowed.add(node.target.id)

    def visit_AugAssign(self, node):
        self._start(node)
        if isinstance(node.target, ast.Name):
            self._access(node.target.id, node.target, "reads")
            self._access(node.target.id, node.target, "modifies")
        else:
            self.visit(node.target)
        self.visit(node.value)

    def visit_NamedExpr(self, node):
        self.visit(node.value)
        self.visit(node.target)

    def visit_BoolOp(self, node):
        self.visit(node.values[0])
        before = self.bound.copy()
        for value in node.values[1:]:
            self.visit(value)
        self.bound &= before

    def visit_IfExp(self, node):
        self.visit(node.test)
        before = self.bound.copy()
        self.visit(node.body)
        then, self.bound = self.bound, before
        self.visit(node.orelse)
        self.bound &= then

    def visit_Import(self, node):
        self._start(node)
        for alias in node.names:
            if alias.name == "*":
                self._reference(alias, "unresolved", self.current["label"])
            else:
                self._access(alias.asname or alias.name.split(".")[0], alias, "writes")

    def visit_ImportFrom(self, node):
        if node.module != "__future__":
            self.visit_Import(node)

    def visit_Lambda(self, node):
        # Defaults belong to the enclosing scope. A lambda body has its own scope.
        for default in (*node.args.defaults, *node.args.kw_defaults):
            if default:
                self.visit(default)

    def visit_FunctionDef(self, node):
        is_class = isinstance(node, ast.ClassDef)
        prefix = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
        if is_class:
            prefix = "class"
        self._start(node, label=f"{prefix} {node.name}")
        self.current["end"] = max(node.lineno, node.body[0].lineno - 1)
        for decorator in node.decorator_list:
            self.visit(decorator)
        if is_class:
            for base in (*node.bases, *node.keywords):
                self.visit(base)
        else:
            self.visit_Lambda(node)
        self._access(node.name, node, "writes")

    visit_AsyncFunctionDef = visit_ClassDef = visit_FunctionDef

    def visit_TypeAlias(self, node):
        # Python 3.12+ type aliases have lazily evaluated right-hand sides.
        self._start(node)
        self.visit(node.name)

    def visit_If(self, node):
        self._start(node, "condition", node.test)
        self.visit(node.test)
        self.bound = self._branch(node.body) & self._branch(node.orelse)

    def visit_While(self, node):
        self._start(node, "loop", node.test)
        self.visit(node.test)
        self.bound &= self._branch(node.body)
        self.bound &= self._branch(node.orelse)

    def visit_For(self, node):
        self._start(node, "loop", node.iter)
        self.visit(node.iter)
        before = self.bound.copy()
        self.visit(node.target)
        self._block(node.body)
        self.bound &= before
        self.bound &= self._branch(node.orelse)

    visit_AsyncFor = visit_For

    def visit_With(self, node):
        last = node.items[-1]
        self._start(node, through=last.optional_vars or last.context_expr)
        for item in node.items:
            self.visit(item)
        self._block(node.body)

    visit_AsyncWith = visit_With

    def visit_Try(self, node):
        self.bound &= self._branch(node.body)
        for handler in node.handlers:
            if handler.type:
                label = self._text(handler, handler.type)
                if handler.name:
                    label += " as " + handler.name
                self._start(handler, "condition", handler.type, label)
                self.visit(handler.type)
            if handler.name:
                self._access(handler.name, handler, "writes")
            self.bound &= self._branch(handler.body)
            if handler.name:
                self.bound.discard(self._key(handler.name))
        self.bound &= self._branch(node.orelse)
        self._block(node.finalbody)

    visit_TryStar = visit_Try

    def visit_Match(self, node):
        self._start(node, "condition", node.subject)
        self.visit(node.subject)
        for case in node.cases:
            before = self.bound.copy()
            label = "case " + self._text(case.pattern, case.guard)
            self._start(case.pattern, "condition", case.guard, label)
            self.visit(case.pattern)
            if case.guard:
                self.visit(case.guard)
            self._block(case.body)
            self.bound &= before

    def visit_MatchAs(self, node):
        self.generic_visit(node)
        if self.capture and node.name:
            self._access(node.name, node, "writes")

    visit_MatchStar = visit_MatchAs

    def visit_MatchMapping(self, node):
        self.generic_visit(node)
        if self.capture and node.rest:
            self._access(node.rest, node, "writes")

    def visit_MatchOr(self, node):
        # Alternatives bind the same names. Visit every pattern's reads, but
        # don't report a second assignment just because an alternative exists.
        self.visit(node.patterns[0])
        before, self.capture = self.capture, False
        for alternative in node.patterns[1:]:
            self.visit(alternative)
        self.capture = before

    def visit_ListComp(self, node):
        # The outermost iterable is evaluated before entering the implicit scope.
        self.visit(node.generators[0].iter)
        outer, before = self.comp_names, self.bound.copy()
        self.comprehensions += 1
        self.comp_names = outer.copy()
        prefix = f"{self.prefix}c:{self.comprehensions}:"
        for gen in node.generators:
            for target in _targets(gen.target):
                self.comp_names[target.id] = prefix + target.id
        for i, gen in enumerate(node.generators):
            if i:
                self.visit(gen.iter)
            self.visit(gen.target)
            for test in gen.ifs:
                self.visit(test)
        if isinstance(node, ast.DictComp):
            self.visit(node.key)
            self.visit(node.value)
        else:
            self.visit(node.elt)
        self.comp_names, self.bound = outer, before

    visit_SetComp = visit_DictComp = visit_GeneratorExp = visit_ListComp
