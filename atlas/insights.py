"""Static review hints and a source-indexed map of dependencies."""

from __future__ import annotations

import ast
import json
import posixpath
import re
from collections import Counter, defaultdict, deque

from . import polyglot
from .catalog import CATALOG
from .polyflow import _BRANCH, _LOOPS, FLOW_LANGUAGES


def _finding(kind, node, label, detail, line=None):
    return {
        "kind": kind,
        "label": label,
        "detail": detail,
        "file": node["file"],
        "line": line or node["line"],
        "id": node["id"],
    }


def _components(out, incoming):
    """Kosaraju's algorithm, iterative to handle the whole 1,000-file limit."""
    seen, order = set(), []
    for first in out:
        if first in seen:
            continue
        stack = [(first, False)]
        while stack:
            key, done = stack.pop()
            if done:
                order.append(key)
            elif key not in seen:
                seen.add(key)
                stack.append((key, True))
                stack.extend((n, False) for n in out[key] if n not in seen)
    for first in reversed(order):
        if first not in seen:
            continue
        stack = [first]
        component = set()
        while stack:
            key = stack.pop()
            if key in seen:
                seen.remove(key)
                component.add(key)
                stack.extend(incoming[key])
        yield component


def _cycles(graph):
    nodes = {n["id"]: n for n in graph["nodes"]}
    out = {key: {} for key in nodes}
    incoming = defaultdict(list)
    for e in graph["edges"]:
        a, b = e["source"], e["target"]
        if e["kind"] == "imports" and a in nodes and b in nodes:
            out[a][b] = e["line"]
            incoming[b].append(a)
    for group in _components(out, incoming):
        start = min(group)
        if len(group) == 1 and start not in out[start]:
            continue
        # Find a shortest return path through start. An arbitrary ordering
        # of a strongly connected group might imply nonexistent edges.
        toward_start = {start: None}
        queue = deque([start])
        while queue:
            here = queue.popleft()
            if here in out[start] and (here != start or len(group) == 1):
                break
            for origin in incoming[here]:
                if origin in group and origin not in toward_start:
                    toward_start[origin] = here
                    queue.append(origin)
        path = [start, here]
        while path[-1] != start:
            path.append(toward_start[path[-1]])
        names = [nodes[key]["file"] for key in path]
        label = (
            " → ".join(names) if len(names) <= 6 else f"Import cycle through {len(names) - 1} files"
        )
        detail = f"Resolved import loop in a group of {len(group)} files. " + " → ".join(names)
        yield _finding("cycle", nodes[start], label, detail, out[start][path[1]])


_MIN_DECISIONS = 5
_JS = {"javascript", "typescript", "tsx"}
_PY_FUNCTIONS = (ast.FunctionDef, ast.AsyncFunctionDef)
_PY_DECISIONS = (
    ast.If,
    ast.IfExp,
    ast.For,
    ast.AsyncFor,
    ast.While,
    ast.ExceptHandler,
    ast.match_case,
)
_DECISIONS = (
    _BRANCH
    | _LOOPS
    | {
        "switch_case",
        "ternary_expression",
        "conditional_expression",
        "catch_clause",
        "case_clause",
        "match_arm",
        "switch_rule",
        "guard_statement",
    }
)
_NEW_SCOPE = (
    polyglot.FUNCTIONS
    | polyglot.METHODS
    | polyglot.CLASSES
    | {
        "lambda",
        "lambda_expression",
        "function_expression",
        "arrow_function",
        "closure_expression",
    }
)
_WORD = re.compile(r"[\w$]+")
_SKIP_NAME = re.compile(
    r"^(?:__.*__|main|Main|init|setUp|tearDown|setup|teardown|setUpClass|tearDownClass|"
    r"test_.*|pytest_.*|setup_.*|teardown_.*|.*_test)$"
)


def _manifests(sources):
    """A literal name in a manifest is evidence of a declaration only."""
    declared = {}
    for path, source in sources.items():
        name = posixpath.basename(path)
        if name == "package.json":
            try:
                data = json.loads(source)
            except (ValueError, RecursionError):
                continue
            if not isinstance(data, dict):
                continue
            names = set()
            for field in (
                "dependencies",
                "devDependencies",
                "peerDependencies",
                "optionalDependencies",
            ):
                if isinstance(data.get(field), dict):
                    names.update(data[field])
            declared[path] = names
        elif name == "requirements.txt":
            declared[path] = set(
                re.findall(r"(?m)^[ \t]*([\w.-]+)(?=[\[ \t<>=~!@;\r\n]|$)", source)
            )
    return declared


def _nearest(path, name, mapping):
    folder = posixpath.dirname(path)
    while True:
        item = mapping.get(posixpath.join(folder, name))
        if item is not None:
            return item
        if not folder or folder == posixpath.dirname(folder):
            return ()
        folder = posixpath.dirname(folder)


def _python_roots(sources):
    roots = set()
    for path in sources:
        if not path.endswith((".py", ".pyw", ".pyi")):
            continue
        parts = posixpath.splitext(path)[0].split("/")
        roots.add(parts[0])
        if len(parts) > 1 and parts[0] == "src":
            roots.add(parts[1])
    return roots


def _python_imports(node, references, local_names, declared):
    if isinstance(node, ast.ImportFrom):
        if node.level or not node.module:
            return
        names = ((node.module, f"{node.module}.{a.name}") for a in node.names)
    else:
        names = ((a.name, a.name) for a in node.names)
    for module, label in names:
        status = references.get((node.lineno, label))
        name = module.partition(".")[0]
        if status == "stdlib":
            kind = "Python standard library"
        elif status == "unresolved" and name not in local_names:
            kind = "Listed in requirements.txt" if name in declared else "Unresolved Python import"
        else:
            continue
        yield name, f"{label} · {kind}"


def _literal(node):
    if node is None or node.end_byte - node.start_byte > 1024:
        return ""
    text = node.text.decode("utf-8", "replace")
    if len(text) < 2 or text[0] not in "'\"\x60" or text[-1] != text[0]:
        return ""
    if any(c in text for c in ("\\", "$" + "{", "#{", "\n")):
        return ""
    return text[1:-1]


def _js_import(node, references, declared):
    source = polyglot.field(node, "source")
    dynamic = False
    if node.type == "call_expression":
        name = polyglot.read(polyglot.field(node, "function"))
        args = polyglot.field(node, "arguments")
        if name not in ("require", "import") or not args or args.named_child_count != 1:
            return
        source = args.named_child(0)
        # The linker only records the literal itself when require isn't shadowed.
        if name == "require" and (node.start_point.row + 1, _literal(source)) not in references:
            return
        dynamic = True
    elif not source:
        source = polyglot.field(polyglot.child(node, "import_require_clause"), "source")
    spec = _literal(source)
    if spec.startswith("node:"):
        return spec.split("/")[0], spec + " · Node.js built-in reference"
    match = re.fullmatch(r"((?:@[\w.-]+/)?[\w-][\w.-]*)(?:/[^\s]*)?", spec)
    if match:
        name = match[1]
        kind = "Listed in package.json" if name in declared else "Unresolved JS package"
        prefix = "Dynamic · " if dynamic else ""
        return name, f"{spec} · {prefix}{kind}"


def _native_import(node, lang, refs, declared, local):
    """Use grammar fields, not free-form source text or unresolved call names."""
    t = node.type
    if lang in _JS and t in {"import_statement", "export_statement", "call_expression"}:
        return _js_import(node, refs, declared)
    if t == "preproc_include":
        value = polyglot.field(node, "path")
        if value and value.type == "system_lib_string":
            name = polyglot.read(value).strip("<>")
            return name, f"<{name}> · Include path unresolved"
    if lang in {"java", "kotlin"} and t in ("import_declaration", "import_header"):
        spec = polyglot.read(node.named_child(0))
        if (node.start_point.row + 1, spec) in refs:
            library = spec.startswith(("java.", "kotlin."))
            return spec, spec + (" · Standard library" if library else " · Unresolved JVM import")
    if lang == "go" and t == "import_spec":
        spec = _literal(polyglot.field(node, "path"))
        if (
            spec
            and not spec.startswith((".", "/"))
            and (node.start_point.row + 1, spec) in refs
            and (not local or (spec != local and not spec.startswith(local + "/")))
        ):
            return spec, spec + " · Unresolved Go import"
    if lang == "rust" and t == "use_declaration":
        spec = polyglot.read(polyglot.field(node, "argument"))
        name = spec.partition("::")[0]
        if name.isidentifier() and name not in {"crate", "self", "super"} and name not in local:
            kind = (
                "Rust standard library"
                if name in {"std", "core", "alloc"}
                else "Unresolved Rust import"
            )
            return name, f"{spec} · {kind}"
    if lang == "csharp" and t == "using_directive":
        target = polyglot.read(node.named_children[-1]) if node.named_child_count else ""
        if re.fullmatch(r"[\w.]+", target):
            return target, target + " · Namespace unresolved"
    if lang == "swift" and t == "import_declaration":
        name = polyglot.read(polyglot.child(node, "identifier"))
        return name, name + " · Unresolved Swift module"
    if lang == "dart" and t == "import_specification":
        uri = polyglot.child(polyglot.child(node, "configurable_uri"), "uri")
        spec = _literal(polyglot.child(uri, "string_literal"))
        if spec.startswith("package:"):
            return spec.split("/")[0][8:], spec + " · Unresolved Dart package"
        if spec.startswith("dart:"):
            return spec, spec + " · Dart library"
    require_call = (lang == "ruby" and t == "call") or (
        lang in {"lua", "luau"} and t == "function_call"
    )
    if (
        require_call
        and polyglot.read(polyglot.field(node, "method", "name")) == "require"
        and not polyglot.field(node, "receiver")
    ):
        args = polyglot.field(node, "arguments")
        spec = _literal(args.named_child(0)) if args and args.named_child_count == 1 else ""
        if spec and not spec.startswith((".", "/")):
            return spec, spec + " · Dynamic require, unresolved"


def _eligible(node, lang, sym):
    if lang in _JS:
        if node.type in {"function_declaration", "generator_function_declaration"}:
            return node.parent and node.parent.type != "export_statement"
        if node.type in {"arrow_function", "function_expression"}:
            return (
                node.parent
                and node.parent.type == "variable_declarator"
                and node.parent.parent
                and node.parent.parent.parent
                and node.parent.parent.parent.type != "export_statement"
            )
    if lang == "rust":
        previous = node.prev_named_sibling
        return not polyglot.child(node, "visibility_modifier") and not (
            previous and previous.type == "attribute_item"
        )
    if lang == "go":
        return sym["kind"] == "function" and sym["label"][0].islower()
    if lang in {"c", "cpp"}:
        return polyglot.read(polyglot.child(node, "storage_class_specifier")) == "static"
    if lang in {"csharp", "java"}:
        mods = [
            polyglot.read(c) for c in node.named_children if c.type in {"modifier", "modifiers"}
        ]
        return any("private" in m.split() and "@" not in m for m in mods)
    return False


class _Review:
    def __init__(self, result):
        self.sources = result["sources"]
        self.languages = result["languages"]
        self.files = {n["file"]: n for n in result["project"]["nodes"]}
        self.symbols = {}
        self.references = defaultdict(dict)
        for graph in ("project", "architecture"):
            for node in result[graph]["nodes"]:
                if node["kind"] in ("function", "method"):
                    self.symbols[node["id"]] = node
                for r in node.get("references", ()):
                    self.references[node["file"]][r["line"], r["label"]] = r["status"]
        self.targets = {
            e["target"] for e in result["architecture"]["edges"] if e["kind"] == "calls"
        }
        self.manifests = _manifests(self.sources)
        self.local_names = _python_roots(self.sources)
        self.decisions = Counter()
        self.candidates = set()
        self.uses = defaultdict(dict)
        self.modules = {}

    def add_use(self, path, line, name, label):
        if name:
            # A Python package and an npm package can have the same spelling.
            # Only group uses within an ecosystem.
            lang = self.languages[path]
            if lang in _JS:
                family = "JS/TS"
            elif lang in {"java", "kotlin"}:
                family = "JVM"
            elif lang in {"c", "cpp", "objc", "cuda", "arduino"}:
                family = "C/C++"
            else:
                family = CATALOG[lang]["name"]
            self.uses[name, family][path, line, label] = {
                "file": path,
                "id": self.files[path]["id"],
                "line": line,
                "label": label,
            }

    def python(self, path, tree):
        declared = _nearest(path, "requirements.txt", self.manifests)
        refs = self.references[path]
        stack = [(tree, None)]
        while stack:
            node, owner = stack.pop()
            if isinstance(node, _PY_FUNCTIONS):
                owner = f"{path}:{node.lineno}:{node.name}"
                sym = self.symbols.get(owner)
                if (
                    sym
                    and sym["kind"] == "function"
                    and not node.decorator_list
                    and not path.endswith((".pyi", "__init__.py"))
                ):
                    self.candidates.add(owner)
            elif isinstance(node, (ast.ClassDef, ast.Lambda)):
                owner = None
            elif owner and isinstance(node, _PY_DECISIONS):
                self.decisions[owner] += 1
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                for name, label in _python_imports(node, refs, self.local_names, declared):
                    self.add_use(path, node.lineno, name, label)
            stack.extend((c, owner) for c in ast.iter_child_nodes(node))

    def native(self, path, lang, root):
        if lang not in FLOW_LANGUAGES:
            return
        local = ()
        if lang == "go":
            local = _nearest(path, "go.mod", self.modules)
        elif lang == "rust":
            local = {
                polyglot.read(polyglot.field(n, "name"))
                for n in root.named_children
                if n.type == "mod_item"
            }
        declared = _nearest(path, "package.json", self.manifests) if lang in _JS else ()
        refs = self.references[path]
        stack = [(root, None)]
        while stack:
            node, owner = stack.pop()
            if node.is_error or node.is_missing:
                continue
            if node.type in _NEW_SCOPE:
                owner = None
            if node.named_child_count:
                key = f"decl:{path}:{node.start_byte}:{node.type}"
                sym = self.symbols.get(key)
                if sym and not node.has_error:
                    owner = key
                    if _eligible(node, lang, sym):
                        self.candidates.add(key)
                elif owner and node.type in _DECISIONS and not node.has_error:
                    self.decisions[owner] += 1
                if not node.has_error:
                    use = _native_import(node, lang, refs, declared, local)
                    if use:
                        self.add_use(path, node.start_point.row + 1, *use)
                stack.extend((c, owner) for c in node.named_children)

    def health(self):
        for key, count in self.decisions.most_common():
            if count >= _MIN_DECISIONS:
                sym = self.symbols[key]
                yield _finding(
                    "complexity",
                    sym,
                    f"{sym['label']} · {count} decisions",
                    "Counts recognized branches, loops and handlers in this function. Review whether any independent paths could be simplified.",
                )
        # Count all mentions, even in comments and string literals, so exported
        # names, callback registrations and unresolved callers suppress a hint.
        candidates = [self.symbols[k] for k in self.candidates - self.targets]
        names = {n["label"] for n in candidates}
        if not names:
            return
        counts = Counter()
        for src in self.sources.values():
            for token in _WORD.finditer(src):
                if token[0] in names:
                    counts[token[0]] += 1
        for n in sorted(candidates, key=lambda n: (n["file"], n["line"], n["id"])):
            name = n["label"]
            if counts[name] == 1 and not _SKIP_NAME.fullmatch(name):
                yield _finding(
                    "unused",
                    n,
                    name,
                    "No other mention in the selected source. Check external callers, framework hooks and dynamic lookups before removing it.",
                )


def insights(result, trees=None, roots=None):
    """Reuse the parsed files from engine.project. Standalone callers may pass just the project."""
    review = _Review(result)
    if trees is None or roots is None:
        from .engine import PythonAdapter

        trees, roots = {}, {}
        for path in review.files:
            source = review.sources[path]
            lang = result["languages"][path]
            if lang == "python":
                trees[path], _ = PythonAdapter.parse(path, source)
            elif lang in FLOW_LANGUAGES or lang == "gomod":
                roots[path], _ = polyglot.parse(lang, source)
    for path, root in roots.items():
        if result["languages"][path] == "gomod":
            directive = polyglot.child(root, "module_directive")
            if directive and directive.named_child_count:
                review.modules[path] = polyglot.read(directive.named_child(0))
    for path, tree in trees.items():
        review.python(path, tree)
    for path, root in roots.items():
        review.native(path, result["languages"][path], root)
    counts = Counter(name for name, _ in review.uses)
    dependencies = []
    for (name, family), uses in sorted(
        review.uses.items(), key=lambda item: (item[0][0].casefold(), item[0][1])
    ):
        title = name if counts[name] == 1 else f"{name} ({family})"
        dependencies.append({"name": title, "uses": [uses[k] for k in sorted(uses)]})
    return {"health": [*_cycles(result["project"]), *review.health()], "dependencies": dependencies}
