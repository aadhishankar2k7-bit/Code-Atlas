"""Static Python import and symbol graphs. Never import project modules.

First index every scope, including names that hide other definitions. Resolve
imports and call sites only once the whole project has been indexed. A missing
or ambiguous binding produces a source reference instead of a speculative edge.
"""

from __future__ import annotations

import ast
import builtins
import sys
from dataclasses import dataclass, field
from pathlib import PurePosixPath


def _display(expr: ast.AST) -> str:
    try:
        text = ast.unparse(expr)
        return text if len(text) <= 160 else text[:159] + "…"
    except (RecursionError, ValueError):
        return "…"


class _Graph:
    def __init__(self):
        self.nodes = {}
        self.edges = {}

    def link(self, source: str, target: str, kind: str, line: int):
        key = source, target, kind
        edge = self.edges.setdefault(
            key, {"source": source, "target": target, "kind": kind, "lines": set()}
        )
        edge["lines"].add(line)

    def export(self):
        edges = []
        for edge in self.edges.values():
            lines = sorted(edge["lines"])
            edges.append(dict(edge, lines=lines, line=lines[0]))
        return {"nodes": list(self.nodes.values()), "edges": edges}


class _Unknown(Exception):
    """A reference without a unique target in the selected source tree."""


@dataclass
class _Import:
    path: tuple[str, ...]
    member: str | None
    level: int
    line: int
    # "import a.b" binds a and requires ".b" to access that module.
    tail: tuple[str, ...] = ()
    target: _Scope | None = None
    status: str = "unresolved"

    @property
    def label(self):
        parts = self.path + ((self.member,) if self.member else ())
        return "." * self.level + ".".join(parts)


@dataclass
class _Binding:
    value: _Scope | _Import | ast.expr | None
    position: tuple[int, int]
    receiver: bool = False
    conditional: bool = False


@dataclass(eq=False)
class _Scope:
    node: dict
    parent: _Scope | None = None
    names: dict[str, list[_Binding]] = field(default_factory=dict)
    declarations: dict[str, str] = field(default_factory=dict)
    wildcard: bool = False
    temporary: bool = False
    custom_factory: bool = False
    guarded: int = 0
    decorated: bool = False

    @property
    def kind(self):
        return "temporary" if self.temporary else self.node["kind"]

    def bind(self, name, at, value=None, receiver=False):
        pos = (at.end_lineno, at.end_col_offset)
        self.names.setdefault(name, []).append(_Binding(value, pos, receiver, bool(self.guarded)))

    def outer(self):
        # A class body is not a lexical closure for its methods.
        scope = self.parent
        while scope and scope.kind == "class":
            scope = scope.parent
        return scope

    def lookup(self, name):
        scope = self
        while scope:
            if scope.wildcard:
                raise _Unknown("dynamic")
            if name in scope.names:
                return scope
            if scope.declarations.get(name) == "global":
                while scope.parent:
                    scope = scope.parent
                if name in scope.names:
                    return scope
                break
            scope = scope.outer()
        if name == "__import__":
            raise _Unknown("dynamic")
        raise _Unknown("builtin" if name in vars(builtins) else "unresolved")

    def reference(self, label, line, status):
        ref = {"label": label, "line": line, "status": status}
        self.node.setdefault("references", []).append(ref)


class _Index(ast.NodeVisitor):
    """Collect scope-local bindings and defer references until all files exist."""

    def __init__(self):
        self.project = _Graph()
        self.arch = _Graph()
        self.modules = {}
        self.imports = []
        self.uses = []
        self.writes = []
        self.scopes = []
        self.has_definitions = set()
        self.scope: _Scope

    def scan(self, path, tree, source):
        key = "file:" + path
        file = {
            "id": key,
            "label": PurePosixPath(path).name,
            "kind": "file",
            "file": path,
            "line": 1,
            "end": max(1, len(source.splitlines())),
        }
        self.project.nodes[key] = file
        self.scope = self.modules[path] = _Scope(file)
        self.visit(tree)

    def _body(self, scope, body):
        previous, self.scope = self.scope, scope
        for stmt in body:
            self.visit(stmt)
        self.scope = previous

    def _guard(self, node):
        # A single declaration inside a branch can still be absent at the
        # call site. Keep the declaration in the map, but don't infer a call.
        self.scope.guarded += 1
        self.generic_visit(node)
        self.scope.guarded -= 1

    visit_If = visit_IfExp = visit_Match = visit_While = _guard
    visit_For = visit_AsyncFor = visit_Try = visit_TryStar = _guard

    def _definition(self, node, kind, signature):
        owner = self.scope.node
        path = owner["file"]
        key = f"{path}:{node.lineno}:{node.name}"
        data = {
            "id": key,
            "kind": kind,
            "file": path,
            "label": node.name,
            "signature": signature,
            "line": node.lineno,
            "end": node.end_lineno,
        }
        self.arch.nodes[key] = data
        self.has_definitions.add(path)
        if owner["kind"] != "file":
            data["parent"] = owner["id"]
            self.arch.link(owner["id"], key, "defines", node.lineno)
        child = _Scope(data, self.scope)
        self.scopes.append(child)
        self.scope.bind(node.name, node, child)
        for decorator in node.decorator_list:
            self.visit(decorator)
        return child

    def visit_ClassDef(self, node):
        bases = ", ".join(map(_display, node.bases))
        signature = node.name + (f"({bases})" if bases else "")
        child = self._definition(node, "class", signature)
        child.custom_factory = bool(node.keywords or node.decorator_list)
        for base in node.bases:
            # Inheritance belongs to the child but bases use the outer scope.
            self.uses.append((child, self.scope, base, "inherits"))
            self.visit(base)
        for keyword in node.keywords:
            self.visit(keyword)
        self._body(child, node.body)

    def visit_FunctionDef(self, node):
        kind = "method" if self.scope.kind == "class" else "function"
        child = self._definition(node, kind, f"{node.name}({_display(node.args)})")
        child.decorated = any(
            _display(d) not in ("staticmethod", "classmethod") for d in node.decorator_list
        )
        self._arguments(node, child)
        self._body(child, node.body)

    visit_AsyncFunctionDef = visit_FunctionDef

    def _arguments(self, node, child):
        args = node.args
        for default in args.defaults + args.kw_defaults:
            if default is not None:
                self.visit(default)
        positional = args.posonlyargs + args.args
        params = positional + args.kwonlyargs + [args.vararg, args.kwarg]
        decorators = [_display(d) for d in getattr(node, "decorator_list", [])]
        for arg in params:
            if not arg:
                continue
            if (
                child.kind == "method"
                and positional
                and arg == positional[0]
                and decorators in ([], ["classmethod"])
            ):
                child.bind(arg.arg, arg, self.scope, receiver=not decorators)
            else:
                child.bind(arg.arg, arg)

    def visit_Lambda(self, node):
        # A lambda is a deferred callable, not an invocation by its container.
        self._arguments(node, _Scope(self.scope.node, self.scope, temporary=True))
        for expr in ast.walk(node.body):
            if isinstance(expr, ast.Call):
                self.scope.reference(_display(expr.func), expr.lineno, "dynamic")

    def visit_ListComp(self, node):
        outer = self.scope
        child = _Scope(outer.node, outer, temporary=True)
        for gen in node.generators:
            self.visit(gen.iter)
            self.scope = child
            self.visit(gen.target)
            for condition in gen.ifs:
                self.visit(condition)
        if isinstance(node, ast.DictComp):
            self.visit(node.key)
            self.visit(node.value)
        else:
            self.visit(node.elt)
        self.scope = outer

    visit_SetComp = visit_DictComp = visit_GeneratorExp = visit_ListComp

    def visit_NamedExpr(self, node):
        scope = self.scope
        while scope.temporary:
            scope = scope.parent
        scope.bind(node.target.id, node.target)
        self.visit(node.value)

    def visit_Import(self, node):
        for alias in node.names:
            path = tuple(alias.name.split("."))
            tail = () if alias.asname else path[1:]
            spec = _Import(path, None, 0, node.lineno, tail)
            self.imports.append((self.scope, spec))
            self.scope.bind(alias.asname or path[0], node, spec)

    def visit_ImportFrom(self, node):
        path = tuple(node.module.split(".")) if node.module else ()
        for alias in node.names:
            spec = _Import(path, alias.name, node.level, node.lineno)
            self.imports.append((self.scope, spec))
            if alias.name == "*":
                self.scope.wildcard = True
            else:
                self.scope.bind(alias.asname or alias.name, node, spec)

    def visit_Assign(self, node):
        if all(isinstance(t, ast.Name) for t in node.targets):
            for target in node.targets:
                self.scope.bind(target.id, node, node.value)
            self.visit(node.value)
        else:
            self.generic_visit(node)

    def visit_AnnAssign(self, node):
        if isinstance(node.target, ast.Name):
            self.scope.bind(node.target.id, node, node.value)
        else:
            self.visit(node.target)
        if node.value:
            self.visit(node.value)

    def visit_Name(self, node):
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            self.scope.bind(node.id, node)

    def visit_Attribute(self, node):
        if isinstance(node.ctx, (ast.Store, ast.Del)):
            self.writes.append((self.scope, node))
        self.visit(node.value)

    def visit_Global(self, node):
        declaration = "global" if isinstance(node, ast.Global) else "nonlocal"
        for name in node.names:
            self.scope.declarations[name] = declaration

    visit_Nonlocal = visit_Global

    def visit_ExceptHandler(self, node):
        if node.name:
            self.scope.bind(node.name, node)
        self.generic_visit(node)

    visit_MatchAs = visit_MatchStar = visit_ExceptHandler

    def visit_MatchMapping(self, node):
        if node.rest:
            self.scope.bind(node.rest, node)
        self.generic_visit(node)

    def visit_Call(self, node):
        self.uses.append((self.scope, self.scope, node.func, "calls"))
        self.generic_visit(node)


class _Modules:
    """Index exact paths, plus the conventional src/ source root."""

    def __init__(self, modules):
        self.paths = {}
        self.absolute = {}
        src_is_package = any(
            PurePosixPath(p).with_suffix("").as_posix() == "src/__init__" for p in modules
        )
        for path, scope in modules.items():
            file = PurePosixPath(path)
            if file.suffix == ".pyi" and file.with_suffix(".py").as_posix() in modules:
                continue  # A type stub does not take precedence over the implementation.
            parts = file.with_suffix("").parts
            if parts[-1] == "__init__":
                parts = parts[:-1]
            self.paths.setdefault(parts, []).append(scope)
            self.absolute.setdefault(parts, []).append(scope)
            if parts[:1] == ("src",) and not src_is_package:
                self.absolute.setdefault(parts[1:], []).append(scope)

    def resolve(self, path, spec):
        base = spec.path
        table = self.absolute
        if spec.level:
            table = self.paths
            parts = PurePosixPath(path).parts
            if spec.level > len(parts):
                raise _Unknown("unresolved")
            base = parts[: -spec.level] + base
        elif base[0] in sys.builtin_module_names:
            raise _Unknown("stdlib")
        candidates = table.get(base, [])
        if len(candidates) > 1:
            raise _Unknown("ambiguous")
        origin = candidates[0] if candidates else None
        if spec.member and spec.member != "*":
            # "from package import item" can select a symbol or a submodule.
            # An explicit package export takes precedence over a sibling file.
            exported = origin and spec.member in origin.names
            if not exported or (origin.node["file"] == path and not spec.path):
                sub = table.get(base + (spec.member,), [])
                if len(sub) > 1:
                    raise _Unknown("ambiguous")
                if sub and (not origin or PurePosixPath(origin.node["file"]).stem == "__init__"):
                    spec.member = None
                    return sub[0]
                if origin and origin.node["file"] == path and not spec.path:
                    raise _Unknown("unresolved")
        if origin:
            return origin
        if not spec.level and base[0] in sys.stdlib_module_names:
            raise _Unknown("stdlib")
        raise _Unknown("unresolved")


@dataclass(frozen=True)
class _Target:
    scope: _Scope
    instance: bool = False


def _resolve(scope, expr, depth=0):
    """Follow explicit names, imported aliases, and simple instance receivers."""
    if depth > 32:
        raise _Unknown("dynamic")
    attrs = []
    while isinstance(expr, ast.Attribute):
        attrs.append(expr.attr)
        expr = expr.value
    if isinstance(expr, ast.Call):
        try:
            factory = _resolve(scope, expr.func, depth + 1)
        except _Unknown:
            # Calling a return value, e.g. getattr(obj, name)(), is dynamic
            # even if the inner call is to a known builtin.
            raise _Unknown("dynamic") from None
        cls = factory.scope
        if factory.instance or cls.kind != "class" or cls.custom_factory or "__new__" in cls.names:
            raise _Unknown("dynamic")
        return _member(_Target(cls, instance=True), attrs, depth + 1)
    if not isinstance(expr, ast.Name):
        raise _Unknown("dynamic")
    owner = scope.lookup(expr.id)
    position = (expr.lineno, expr.col_offset) if owner == scope else None
    return _bound(owner, expr.id, attrs, depth, position)


def _member(target, attrs, depth):
    if not attrs:
        return target
    scope = target.scope
    if scope.kind not in ("class", "file") or scope.wildcard:
        raise _Unknown("dynamic")
    return _bound(scope, attrs.pop(), attrs, depth)


def _bound(scope, name, attrs, depth, position=None):
    if depth > 32:
        raise _Unknown("dynamic")  # e.g. cyclic re-exports
    choices = scope.names.get(name, [])
    if len(choices) > 1 and all(isinstance(b.value, _Import) and b.value.tail for b in choices):
        # Multiple "import pkg.sub" statements bind the same package name.
        parts = tuple(reversed(attrs))
        choices = [b for b in choices if parts[: len(b.value.tail)] == b.value.tail]
    if len(choices) != 1:
        raise _Unknown("ambiguous" if choices else "unresolved")
    binding = choices[0]
    if binding.conditional:
        raise _Unknown("ambiguous")
    if position and binding.position > position:
        raise _Unknown("unresolved")
    value = binding.value
    if isinstance(value, _Import):
        if not value.target:
            if value.status == "stdlib" and value.path == ("importlib",):
                member = value.member or (attrs[-1] if attrs else None)
                if member in ("import_module", "__import__"):
                    raise _Unknown("dynamic")
            raise _Unknown(value.status)
        for part in value.tail:
            if not attrs or attrs.pop() != part:
                raise _Unknown("dynamic")
        if value.member:
            attrs.append(value.member)
        return _member(_Target(value.target), attrs, depth + 1)
    if isinstance(value, ast.expr):
        return _member(_resolve(scope, value, depth + 1), attrs, depth + 1)
    if isinstance(value, _Scope):
        if value.decorated:
            raise _Unknown("dynamic")
        return _member(_Target(value, binding.receiver), attrs, depth + 1)
    raise _Unknown("dynamic")


def _link_imports(index):
    modules = _Modules(index.modules)
    for owner, spec in index.imports:
        path = owner.node["file"]
        source = index.modules[path]
        try:
            spec.target = modules.resolve(path, spec)
            index.project.link(source.node["id"], spec.target.node["id"], "imports", spec.line)
            if spec.member == "*":
                raise _Unknown("dynamic")
            if spec.member and spec.member not in spec.target.names:
                raise _Unknown("unresolved")
        except _Unknown as exc:
            spec.status = str(exc)
            source.reference(spec.label, spec.line, spec.status)
            if owner != source:
                owner.reference(spec.label, spec.line, spec.status)


def _mark_factories(index):
    """An inherited constructor can return a completely different object."""
    children = {}
    for child, scope, expr, kind in index.uses:
        if kind != "inherits":
            continue
        try:
            base = _resolve(scope, expr).scope
        except _Unknown:
            child.custom_factory = True
            continue
        children.setdefault(base, []).append(child)
    pending = [
        c
        for c in index.scopes
        if c.kind == "class"
        and (c.custom_factory or "__new__" in c.names or "__getattribute__" in c.names)
    ]
    while pending:
        base = pending.pop()
        base.custom_factory = True
        pending.extend(children.pop(base, []))


def _invalidate_writes(index):
    """Do not trust bindings replaced through global, nonlocal or attribute writes."""
    for scope in index.scopes:
        for name, declaration in scope.declarations.items():
            if name not in scope.names:
                continue
            if declaration == "global":
                owner = index.modules[scope.node["file"]]
            else:
                owner = scope.outer()
                while owner and owner.kind != "file" and name not in owner.names:
                    owner = owner.outer()
            if owner:
                owner.names[name] = []
            scope.names[name] = []
    for scope, node in index.writes:
        try:
            owner = _resolve(scope, node.value).scope
            if owner.kind in ("class", "file") and node.attr in owner.names:
                owner.names[node.attr] = []
        except _Unknown:
            pass


def analyze(trees: dict[str, ast.Module], sources: dict[str, str]) -> dict:
    """Return directed project and architecture graphs for parsed Python files."""
    index = _Index()
    for path, tree in trees.items():
        index.scan(path, tree, sources[path])
    _link_imports(index)
    _mark_factories(index)
    _invalidate_writes(index)
    for owner, lookup, expr, kind in index.uses:
        try:
            resolved = _resolve(lookup, expr)
            target = resolved.scope
            if (
                resolved.instance
                or target.kind == "file"
                or (kind == "inherits" and target.kind != "class")
            ):
                raise _Unknown("dynamic")
            index.arch.link(owner.node["id"], target.node["id"], kind, expr.lineno)
        except _Unknown as exc:
            owner.reference(_display(expr), expr.lineno, str(exc))
    connected = {edge["source"] for edge in index.arch.edges.values()}
    for path, module in index.modules.items():
        key = module.node["id"]
        if key in connected or path not in index.has_definitions:
            index.arch.nodes[key] = dict(module.node, kind="module")
    return {"project": index.project.export(), "architecture": index.arch.export()}
