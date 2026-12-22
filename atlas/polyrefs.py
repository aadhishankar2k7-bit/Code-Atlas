"""Tree-sitter links from explicit declarations, bindings and import paths.

No short-name search across unrelated files. Overloads, unknown receivers
and ambiguous imports stay references. No source is loaded from disk.
"""

from __future__ import annotations

import posixpath
import re
from collections import defaultdict

from .catalog import EXECUTABLE
from .symbols import _Graph

_JS = {"javascript", "typescript", "tsx"}
_NATIVE = {"c", "cpp", "objc", "cuda", "arduino", "glsl", "hlsl", "ispc"}
_STATIC_METHODS = _JS | {"java", "csharp", "cpp", "dart", "swift", "php", "ruby"}
_RECEIVERS = {
    "this": _JS | {"qmljs", "java", "csharp", "cpp", "dart", "kotlin", "scala", "solidity", "apex"},
    "$this": {"php"},
    "self": {"swift", "ruby", "rust", "gdscript"},
    "Self": {"swift", "rust"},
}
_MEMBER_SCOPE = {
    "java",
    "csharp",
    "cpp",
    "kotlin",
    "swift",
    "dart",
    "scala",
    "ruby",
    "solidity",
    "apex",
}
_CALLS = {
    "call_expression",
    "method_invocation",
    "invocation_expression",
    "function_call_expression",
    "member_call_expression",
    "scoped_call_expression",
    "function_call",
    "call",
    "new_expression",
    "object_creation_expression",
    "command",
}
_LAMBDAS = {
    "lambda",
    "lambda_expression",
    "lambda_literal",
    "anonymous_function",
    "function_expression",
    "arrow_function",
    "function_literal",
    "closure_expression",
}
_BINDERS = {
    "formal_parameters",
    "formal_parameter_list",
    "function_value_parameters",
    "method_parameters",
    "parameter_list",
    "parameter",
    "ParamDecl",
    "catch_clause",
    "let_declaration",
    "short_var_declaration",
    "var_spec",
    "const_spec",
    "variable_declaration",
    "initialized_variable_definition",
    "assignment_expression",
    "assignment_statement",
    "augmented_assignment_expression",
    "assignment",
    "preproc_def",
    "preproc_function_def",
    "property_declaration",
    "for_in_statement",
    "range_clause",
    "foreach_statement",
}
_NAMES = {
    "identifier",
    "IDENTIFIER",
    "simple_identifier",
    "variable_name",
    "shorthand_property_identifier_pattern",
    "name",
    "word",
}
_IDENTIFIER = re.compile(r"(?:[^\W\d]|[$])[\w$]*[!?]?\Z")
_IMPORTS = {
    "import_statement",
    "import_declaration",
    "import_header",
    "using_directive",
    "use_declaration",
    "namespace_use_declaration",
    "include_expression",
    "include_once_expression",
    "require_expression",
    "require_once_expression",
    "preproc_include",
    "import_specification",
    "import_spec",
    "use_statement",
}


def _field(node, *names):
    for name in names:
        child = node.child_by_field_name(name)
        if child is not None:
            return child
    return None


def _text(node):
    return (
        node.text.decode("utf-8", "replace")
        if node and node.end_byte - node.start_byte <= 2048
        else ""
    )


def _line(node):
    return node.start_point.row + 1


def _walk(node):
    stack = [node]
    while stack:
        child = stack.pop()
        yield child
        stack.extend(reversed(child.named_children))


def _first(node, *kinds):
    return next((child for child in _walk(node) if child.type in kinds), None)


def _literal(node):
    s = _text(node)
    if len(s) >= 2 and s[0] in "'\"\x60" and s[0] == s[-1] and "\\" not in s and "$" + "{" not in s:
        return s[1:-1]
    return ""


def _ref(owner, label, line, status="unresolved"):
    owner.setdefault("references", []).append(
        {"label": (label or "computed expression")[:160], "line": line, "status": status}
    )


def _relative(path, spec, paths, suffixes=()):
    if not spec or spec.startswith("/") or ":" in spec or "\\" in spec:
        return None
    name = posixpath.normpath(posixpath.join(posixpath.dirname(path), spec))
    matches = {name + s for s in ("", *suffixes) if name + s in paths}
    return next(iter(matches)) if len(matches) == 1 else None


def _single(choices):
    return choices[0] if len(choices) == 1 else None


def _call_target(node, lang):
    if node.type == "command":
        return _text(_field(node, "name", "command_name")) if lang in {"bash", "powershell"} else ""
    if node.type in ("object_creation_expression", "new_expression"):
        return _text(_field(node, "constructor", "type") or node.named_child(0))
    if node.type in ("method_invocation", "member_call_expression", "scoped_call_expression") or (
        lang == "ruby" and node.type == "call"
    ):
        receiver = _field(node, "object", "scope", "receiver")
        name = _text(_field(node, "name", "method"))
        return (_text(receiver) + "." if receiver else "") + name
    target = _field(node, "function", "name", "target") or node.named_child(0)
    if target and target.type == "generic_function":
        target = _field(target, "function")
    if lang == "julia" and node.parent and node.parent.type in ("signature", "where_expression"):
        return ""
    return _text(target) or "computed expression"


def _dart_target(node):
    if not node.named_child(0) or node.named_child(0).type != "argument_part":
        return ""
    prev = node.prev_named_sibling
    if prev and prev.type == "selector":
        return _text(prev.prev_named_sibling) + _text(prev)
    return _text(prev)


def _declarator(node):
    while node and node.type not in _NAMES:
        # The parentheses around a C function pointer have an unnamed
        # child. Skipping this level loses the actual variable binding.
        if node.type == "parenthesized_declarator":
            node = node.named_child(0)
        else:
            node = _field(node, "declarator")
    return _text(node)


def _body_for_dart(node):
    if node.parent and node.parent.type == "method_signature":
        node = node.parent
    nxt = node.next_named_sibling
    return nxt if nxt and nxt.type == "function_body" else None


def _is_static(node):
    if node.type == "singleton_method":
        return True
    if node.parent and node.parent.type in (
        "method_signature",
        "public_field_definition",
        "field_definition",
    ):
        node = node.parent
    return any(
        child.type in ("static", "static_modifier")
        or child.type in ("modifiers", "modifier", "storage_class_specifier")
        and "static" in _text(child).split()
        for child in node.children
    )


class _Unit:
    def __init__(self, path, lang, root, file, symbols):
        self.path, self.lang, self.root, self.file = path, lang, root, file
        self.scope = file["id"]
        self.scopes = {self.scope: file}
        self.nodes = {}
        self.names = defaultdict(list)
        self.shadow = set()
        self.statics = set()
        self.overrides = set()
        self.js_writes = []
        self.inline_scopes = set()
        self.imports = []
        self.aliases = defaultdict(list)
        self.exports = defaultdict(list)
        self.calls = []
        self.package = ""
        self.go_module = ""
        # Unbracketed PHP namespaces can change between two top-level
        # declarations. A single file namespace cannot model that case.
        self.split_namespace = (
            lang == "php" and sum(n.type == "namespace_definition" for n in root.named_children) > 1
        )
        for node, symbol in symbols:
            if symbol["kind"] not in ("method", "function", "class", "type"):
                continue
            self.nodes[node.id] = symbol
            self.scopes[symbol["id"]] = symbol
            if symbol["kind"] == "method" and _is_static(node):
                self.statics.add(symbol["id"])
            if lang == "dart" and node.type == "function_signature":
                body = _body_for_dart(node)
                if body:
                    self.nodes[body.id] = symbol
            if lang == "go" and node.type == "method_declaration":
                continue
            if lang == "rust":
                ancestor = node.parent
                while ancestor and ancestor.type != "mod_item":
                    ancestor = ancestor.parent
                if ancestor:
                    # An inline module has a separate import and name scope.
                    self.inline_scopes.add(symbol["id"])
                    continue
            key = (symbol.get("parent", self.scope), symbol["label"])
            if node.has_error or not self._visible(node):
                self.shadow.add(key)
            else:
                self.names[key].append(symbol)

    def _visible(self, node):
        if self.split_namespace:
            return False
        if self.lang == "kotlin" and _field(node, "receiver"):
            return False
        parent = node.parent
        while parent and parent.id not in self.nodes and parent != self.root:
            if parent.type in (
                "if_statement",
                "if_expression",
                "preproc_if",
                "preproc_ifdef",
                "for_statement",
                "while_statement",
                "switch_case",
                "internal_module",
                "namespace_definition",
                "object",
                "pair",
            ):
                return False
            if (
                self.lang in _JS
                and parent.type == "statement_block"
                and parent.parent
                and parent.parent.id not in self.nodes
            ):
                return False
            parent = parent.parent
        return True

    def _shadow(self, node, owner):
        t = node.type
        if t == "variable_declarator":
            value = _field(node, "value")
            if value and value.id in self.nodes:
                return
            if (
                self.lang in _JS
                and value
                and value.type == "call_expression"
                and _text(_field(value, "function")) == "require"
                and owner is self.file
                and node.parent
                and node.parent.parent == self.root
            ):
                return
            target = _field(node, "name")
        elif t == "variable_declaration" and self.lang in (_JS | {"csharp", "lua", "luau"}):
            # In these grammars the target is handled by the nested
            # declarator or assignment. Its initializer contains reads.
            return
        elif t in _BINDERS:
            target = _field(node, "pattern", "left", "name", "parameter", "declarator")
            if target is None:
                if t in (
                    "formal_parameters",
                    "formal_parameter_list",
                    "function_value_parameters",
                    "method_parameters",
                    "parameter_list",
                    "parameters",
                    "parameter",
                    "variable_declaration",
                ):
                    target = node
                else:
                    target = node.named_child(0)
        elif t == "declaration" and self.lang in _NATIVE:
            for d in node.children_by_field_name("declarator"):
                ident = _field(d, "declarator")
                if d.type != "function_declarator" or (
                    ident and ident.type == "parenthesized_declarator"
                ):
                    self.shadow.add((owner["id"], _declarator(d)))
            return
        elif t == "arrow_function":
            target = _field(node, "parameter")
        elif t == "parameters" or (
            t == "argument_list"
            and self.lang == "julia"
            and node.parent
            and node.parent.parent
            and node.parent.parent.type == "signature"
        ):
            target = node
        elif t == "function_expression" and self.lang in _JS:
            # A named function expression can have a different local name
            # from the variable holding it. Don't bind it to an outer name.
            target = _field(node, "name")
        else:
            return
        if target:
            if target.type in ("member_expression", "field_expression", "member_access_expression"):
                receiver = _text(_field(target, "object", "value", "expression", "argument"))
                prop = _text(_field(target, "property", "field", "name"))
                if receiver in ("this", "self"):
                    self.shadow.add((owner.get("parent", owner["id"]), prop))
                elif receiver:
                    self.overrides.add((receiver, prop))
                return
            for name in _walk(target):
                if name.type in _NAMES:
                    if self.lang in _JS and t in (
                        "assignment_expression",
                        "augmented_assignment_expression",
                    ):
                        self.js_writes.append((owner, _text(name)))
                    else:
                        self.shadow.add((owner["id"], _text(name)))

    def _invalidate_writes(self):
        # A closure can rebind a surrounding function. Wait until we have
        # seen all local declarations and parameters before walking out.
        for owner, name in self.js_writes:
            here = owner
            while here:
                key = (here["id"], name)
                if here["kind"] not in ("class", "type"):
                    if key in self.shadow:
                        break
                    if key in self.names or here is self.file:
                        self.shadow.add(key)
                        break
                here = self.scopes.get(here.get("parent", self.scope))

    def _js_export(self, node):
        if _field(node, "source"):
            self.imports.append((node, self.file))
            return
        default = any(c.type == "default" for c in node.children)
        declaration = _field(node, "declaration", "value")
        if declaration:
            if declaration.type == "identifier" and default:
                self.exports["default"].append(_text(declaration))
            else:
                for desc in _walk(declaration):
                    symbol = self.nodes.get(desc.id)
                    if symbol and not symbol.get("parent"):
                        self.exports["default" if default else symbol["label"]].append(
                            symbol["label"]
                        )
        else:
            for spec in _walk(node):
                if spec.type == "export_specifier" and not any(
                    c.type == "type" for c in spec.children
                ):
                    local = _text(_field(spec, "name"))
                    self.exports[_text(_field(spec, "alias")) or local].append(local)

    def _common_export(self, node):
        name = _text(_field(node, "left"))
        value = _field(node, "right")
        if not value:
            return
        if name == "module.exports" and value.type == "object":
            for pair in value.named_children:
                if pair.type == "shorthand_property_identifier":
                    self.exports[_text(pair)].append(_text(pair))
                elif pair.type == "pair":
                    self.exports[_text(_field(pair, "key"))].append(_text(_field(pair, "value")))
        elif name == "module.exports":
            self.exports["="].append(_text(value))
        elif re.fullmatch(r"(?:module\.)?exports\.[\w$]+", name):
            self.exports[name.rsplit(".", 1)[1]].append(_text(value))

    def scan(self):
        """Collect all writes and declarations before resolving a single use."""
        stack = [(self.root, self.file, False)]
        while stack:
            node, owner, deferred = stack.pop()
            t = node.type
            if t == "ERROR":
                continue
            if node.id in self.nodes:
                owner = self.nodes[node.id]
                deferred = False
            elif t in _LAMBDAS:
                deferred = True
            stack.extend((child, owner, deferred) for child in reversed(node.named_children))
            if t in ("package_declaration", "package_header", "package_clause"):
                self.package = _text(node.named_child(0))
            if t == "module_directive" and self.lang == "gomod":
                self.go_module = _text(node.named_child(0))
            if t in _IMPORTS and not (self.lang == "go" and t == "import_declaration"):
                self.imports.append((node, owner))
            if t == "mod_item" and self.lang == "rust" and not _field(node, "body"):
                self.imports.append((node, owner))
            if t in ("start_tag", "self_closing_tag") and self.lang in (
                "html",
                "svelte",
                "vue",
                "astro",
            ):
                self.imports.append((node, owner))
            if self.lang not in EXECUTABLE:
                continue
            if self.lang in _JS:
                if t == "export_statement":
                    self._js_export(node)
                if t == "assignment_expression" and node.parent and node.parent.parent == self.root:
                    self._common_export(node)
            self._shadow(node, owner)
            if t in _CALLS:
                name = _call_target(node, self.lang)
                if (self.lang, name) in {
                    ("ruby", "require_relative"),
                    ("ruby", "require"),
                    ("julia", "include"),
                    ("bash", "source"),
                    ("bash", "."),
                    ("lua", "require"),
                    ("luau", "require"),
                } or (self.lang in _JS and name in ("require", "import")):
                    self.imports.append((node, owner))
                elif name:
                    self.calls.append((node, owner, name, "calls", deferred))
            elif self.lang == "dart" and t == "selector":
                if name := _dart_target(node):
                    self.calls.append((node, owner, name, "calls", deferred))
            elif (
                self.lang == "zig"
                and t == "SuffixExpr"
                and node.named_child_count == 2
                and node.named_child(1).type == "FnCallArguments"
            ):
                if node.named_child(0).type == "IDENTIFIER":
                    self.calls.append((node, owner, _text(node.named_child(0)), "calls", deferred))
                elif _text(node.named_child(0)) == "@import":
                    self.imports.append((node, owner))
            elif t in ("superclass", "extends_clause", "class_heritage", "base_class_clause"):
                for base in node.named_children:
                    if base.type in ("identifier", "constant", "type_identifier"):
                        self.calls.append((base, owner, _text(base), "inherits", False))
        self._invalidate_writes()

    def top(self, name):
        if (self.scope, name) in self.shadow:
            return None
        return _single(self.names.get((self.scope, name), []))

    def exported(self, name):
        local = _single(self.exports.get(name, []))
        return self.top(local) if local else None

    def alias(self, local, value, node):
        if not local:
            return
        self.aliases[local].append(value)
        if value is None:
            _ref(self.file, local, _line(node))

    def bind_js(self, node, target):
        if node.type == "import_statement":
            clause = next((c for c in node.named_children if c.type == "import_clause"), None)
            if not clause or any(c.type == "type" for c in node.children):
                return
            for spec in clause.named_children:
                if spec.type == "identifier":
                    self.alias(_text(spec), target.exported("default"), spec)
                elif spec.type == "namespace_import":
                    self.alias(_text(spec.named_child(0)), target, spec)
                elif spec.type == "named_imports":
                    for member in spec.named_children:
                        if member.type != "import_specifier" or any(
                            c.type == "type" for c in member.children
                        ):
                            continue
                        name = _text(_field(member, "name"))
                        self.alias(
                            _text(_field(member, "alias")) or name, target.exported(name), member
                        )
        elif (
            node.type == "call_expression"
            and node.parent
            and node.parent.type == "variable_declarator"
        ):
            if not node.parent.parent or node.parent.parent.parent != self.root:
                return
            pattern = _field(node.parent, "name")
            if not pattern:
                return
            if pattern.type == "identifier":
                self.alias(_text(pattern), target, pattern)
            elif pattern.type == "object_pattern":
                for pair in pattern.named_children:
                    if pair.type in ("pair_pattern", "shorthand_property_identifier_pattern"):
                        name = _text(_field(pair, "key") or pair)
                        local = _text(_field(pair, "value")) or name
                        self.alias(local, target.exported(name), pair)

    def lookup(self, owner, name):
        """A shadowing declaration blocks names in outer scopes and imports."""
        here = owner
        while here:
            key = (here["id"], name)
            if key in self.shadow:
                return None, "dynamic"
            if key in self.names and (
                here["kind"] not in ("class", "type") or self.lang in _MEMBER_SCOPE
            ):
                candidates = self.names[key]
                if here is self.file and name in self.aliases:
                    return None, "ambiguous"
                return _single(candidates), "ambiguous"
            here = (
                self.scopes.get(here.get("parent", self.scope)) if here is not self.file else None
            )
        aliases = self.aliases.get(name, [])
        return _single(aliases), "ambiguous" if len(aliases) > 1 else "unresolved"


def _asset(node):
    tag = _text(node.named_child(0)).lower()
    if tag not in ("link", "script"):
        return ""
    for child in node.named_children:
        if child.type == "attribute" and _text(child.named_child(0)).lower() == (
            "src" if tag == "script" else "href"
        ):
            return _text(_first(child, "attribute_value")).split("?", 1)[0]
    return ""


def _import_path(unit, node, owner, units):
    """Return a displayed reference and one exact source-relative target."""
    t, lang = node.type, unit.lang
    spec = ""
    suffixes = ()
    if lang in _JS:
        if t == "call_expression":
            if _call_target(node, lang) == "import":
                return _text(node), None
            shadow, status = unit.lookup(owner, "require")
            if shadow or status != "unresolved":
                return _text(node), None
            args = _field(node, "arguments")
            if args and args.named_child_count == 1:
                spec = _literal(args.named_child(0))
        else:
            spec = _literal(_field(node, "source"))
        if not spec.startswith(("./", "../")):
            return spec, None
        if not posixpath.splitext(spec)[1]:
            exts = (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts", ".json")
            suffixes = exts + tuple("/index" + s for s in exts)
        elif (
            lang in {"typescript", "tsx"}
            and spec.endswith(".js")
            and not _relative(unit.path, spec, units)
        ):
            return spec, _relative(unit.path, spec[:-3], units, (".ts", ".tsx"))
    elif t == "preproc_include":
        path = _field(node, "path")
        if path and path.type == "system_lib_string":
            return _text(path), None
        spec = _literal(path)
    elif t in ("start_tag", "self_closing_tag"):
        spec = _asset(node)
    elif lang == "zig":
        spec = _literal(_first(node, "STRINGLITERALSINGLE"))
        if not spec.endswith(".zig"):
            return spec, None
    elif lang in {"css", "scss"}:
        spec = _literal(_first(node, "string_value"))
    elif t == "mod_item" and lang == "rust":
        name = _text(_field(node, "name"))
        if node.parent != unit.root or (
            node.prev_named_sibling and node.prev_named_sibling.type == "attribute_item"
        ):
            return name, None
        stem = posixpath.splitext(posixpath.basename(unit.path))[0]
        spec = name if stem in {"main", "lib", "mod"} else stem + "/" + name
        suffixes = (".rs", "/mod.rs")
    elif lang == "dart":
        spec = _literal(_first(node, "string_literal"))
    elif lang == "php" and t != "namespace_use_declaration":
        expr = node.named_child(0)
        if expr and expr.type == "parenthesized_expression":
            expr = expr.named_child(0)
        if (
            expr
            and expr.type == "binary_expression"
            and _text(_field(expr, "left")) == "__DIR__"
            and any(c.type == "." for c in expr.children)
        ):
            spec = _literal(_field(expr, "right")).lstrip("/")
        else:
            spec = _literal(expr)
        if "$" in spec:
            return spec, None
    elif lang in {"julia", "ruby", "lua", "luau"}:
        args = _field(node, "arguments") or _first(node, "argument_list", "arguments")
        spec = _literal(args.named_child(0)) if args else ""
        if lang == "ruby":
            if _call_target(node, lang) != "require_relative":
                return spec, None
            suffixes = (".rb",)
        elif lang in {"lua", "luau"}:
            if not spec.startswith(("./", "../")):
                return spec, None
            suffixes = (".lua", ".luau")
    else:
        return _text(node), None
    return spec, _relative(unit.path, spec, units, suffixes)


class _Packages:
    def __init__(self, units):
        self.jvm = defaultdict(list)
        self.go = defaultdict(list)
        self.go_dirs = defaultdict(list)
        self.go_modules = {}
        for u in units.values():
            if u.lang in ("java", "kotlin"):
                for (scope, name), symbols in u.names.items():
                    if scope == u.scope:
                        key = ".".join(part for part in (u.package, name) if part)
                        self.jvm[u.lang, key].extend((u, s) for s in symbols)
            if u.lang == "gomod" and u.go_module:
                self.go_modules[posixpath.dirname(u.path)] = u.go_module
            if u.lang == "go" and u.package:
                folder = posixpath.dirname(u.path)
                self.go[folder, u.package].append(u)
                if not u.path.endswith("_test.go"):
                    self.go_dirs[folder].append(u)

    def jvm_import(self, u, node):
        spec = _text(node.named_child(0))
        static = any(c.type == "static" for c in node.children)
        key, _, member = spec.rpartition(".") if static else (spec, "", "")
        value = _single(self.jvm.get((u.lang, key), []))
        if not value or any(c.type in ("asterisk", "wildcard_import") for c in node.named_children):
            return spec, None
        target, symbol = value
        alias = _text(_first(node, "import_alias")).removeprefix("as ").strip()
        if static:
            symbol = _single(target.names.get((symbol["id"], member), []))
            if symbol and symbol["id"] not in target.statics:
                symbol = None
            u.alias(member, symbol, node)
        else:
            u.alias(alias or symbol["label"], symbol, node)
        return spec, target.path

    def go_import(self, u, node):
        spec = _literal(_field(node, "path"))
        folder = posixpath.dirname(u.path)
        while folder not in self.go_modules and folder:
            folder = posixpath.dirname(folder)
        prefix = self.go_modules.get(folder)
        if not prefix or not (spec == prefix or spec.startswith(prefix + "/")):
            return spec, None
        destination = posixpath.join(folder, spec[len(prefix) :].lstrip("/")).rstrip("/")
        target = _single(self.go_dirs[destination])
        if not target:
            return spec, None
        u.alias(_text(_field(node, "name")) or target.package, target, node)
        return spec, target.path

    def local_go(self, u, name):
        folder = posixpath.dirname(u.path)
        group = self.go.get((folder, u.package), [])
        values = [
            s for unit in group if not unit.path.endswith("_test.go") and (s := unit.top(name))
        ]
        return _single(values)


def _link_imports(u, units, packages, graph):
    # Index Rust module declarations before their optional use aliases.
    for node, owner in sorted(u.imports, key=lambda pair: pair[0].type == "use_declaration"):
        if node.has_error:
            continue
        if u.lang in {"java", "kotlin"}:
            spec, path = packages.jvm_import(u, node)
        elif u.lang == "go":
            spec, path = packages.go_import(u, node)
        elif u.lang == "rust" and node.type == "use_declaration":
            arg = _field(node, "argument")
            member = _field(arg, "path") if arg and arg.type == "use_as_clause" else arg
            spec = _text(member)
            if posixpath.basename(u.path) in ("main.rs", "lib.rs"):
                spec = spec.removeprefix("crate::")
            prefix, _, attr = spec.removeprefix("self::").partition("::")
            target = _single(u.aliases.get(prefix, []))
            if isinstance(target, _Unit) and attr and node.parent == u.root:
                u.alias(_text(_field(arg, "alias")) or attr, target.top(attr), node)
            else:
                _ref(owner, _text(node), _line(node))
            continue
        else:
            spec, path = _import_path(u, node, owner, units)
        if node.type in ("start_tag", "self_closing_tag") and not spec:
            continue
        if not path:
            status = (
                "dynamic"
                if not spec or node.type in {"command", "call_expression"}
                else "unresolved"
            )
            _ref(owner, spec or _text(node), _line(node), status)
            continue
        target = units[path]
        graph.link(u.scope, target.scope, "imports", _line(node))
        if u.lang in _JS and target.lang in _JS:
            u.bind_js(node, target)
        elif u.lang == "rust" and target.lang == "rust":
            u.alias(_text(_field(node, "name")), target, node)
        elif (
            u.lang == "dart"
            and target.lang == "dart"
            and not any(c.type in ("combinator", "configurable_uri_condition") for c in _walk(node))
        ):
            alias = _text(_field(node, "prefix") or _first(node, "identifier"))
            if alias:
                u.alias(alias, target, node)
            else:
                for scope, name in target.names:
                    if scope == target.scope and not name.startswith("_"):
                        u.alias(name, target.top(name), node)


def _member(unit, symbol, name):
    key = symbol["id"], name
    if key in unit.shadow:
        return None
    if unit.lang in _JS and (
        (symbol["label"], name) in unit.overrides
        or (symbol["label"] + ".prototype", name) in unit.overrides
    ):
        return None
    return _single(unit.names.get(key, []))


def _resolve(u, units, packages, node, owner, name):
    parts = re.split(r"\.|::|->", name)
    if len(parts) > 2 or not all(_IDENTIFIER.fullmatch(part) for part in parts):
        return None, "dynamic"
    if len(parts) == 1:
        target, status = u.lookup(owner, name)
        if isinstance(target, _Unit):
            return target.exported("=") if target.lang in _JS else None, "dynamic"
        if not target and status == "unresolved" and u.lang == "go":
            target = packages.local_go(u, name)
        return target, status
    receiver, member = parts
    if (receiver, member) in u.overrides:
        return None, "dynamic"
    if u.lang in _RECEIVERS.get(receiver, ()):
        parent = u.scopes.get(owner.get("parent"))
        if parent and parent["kind"] in ("class", "type"):
            result = _member(u, parent, member)
            if result and u.lang in _STATIC_METHODS:
                wants_static = u.lang in (_JS | {"ruby"}) and owner["id"] in u.statics
                if wants_static != (result["id"] in u.statics):
                    return None, "dynamic"
            return result, "dynamic"
        return None, "dynamic"
    target, status = u.lookup(owner, receiver)
    if isinstance(target, _Unit):
        if target.lang in _JS:
            return target.exported(member), "unresolved"
        if target.lang == "go" and not member[0].isupper():
            return None, "unresolved"
        if target.lang == "dart" and member.startswith("_"):
            return None, "unresolved"
        return target.top(member), "unresolved"
    if target and target["kind"] in ("class", "type"):
        origin = units[target["file"]]
        result = _member(origin, target, member)
        if result and origin.lang in _STATIC_METHODS and result["id"] not in origin.statics:
            return None, "dynamic"
        return result, "dynamic"
    return None, "ambiguous" if status == "ambiguous" else "dynamic"


def link(roots, langs, files, symbols):
    """Return file imports and resolved uses. Attach other references to owners."""
    units = {
        path: _Unit(path, langs[path], root, files[path], symbols.get(path, []))
        for path, root in roots.items()
    }
    imports, calls = _Graph(), _Graph()
    for unit in units.values():
        unit.scan()
    packages = _Packages(units)
    for unit in units.values():
        _link_imports(unit, units, packages, imports)
    for unit in units.values():
        for node, owner, name, kind, deferred in unit.calls:
            if deferred or node.has_error or owner["id"] in unit.inline_scopes:
                _ref(owner, name, _line(node), "dynamic")
                continue
            target, status = _resolve(unit, units, packages, node, owner, name)
            if target and (
                (kind == "inherits" and target["kind"] not in {"class", "type"})
                or (kind == "calls" and target["kind"] == "type")
                or (
                    unit.lang in _JS
                    and target["kind"] == "class"
                    and kind == "calls"
                    and node.type != "new_expression"
                )
            ):
                target, status = None, "dynamic"
            if target:
                calls.link(owner["id"], target["id"], kind, _line(node))
            else:
                _ref(owner, name, _line(node), status)
    return imports.export()["edges"], calls.export()["edges"]
