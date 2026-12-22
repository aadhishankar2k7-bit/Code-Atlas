"""Build statement-level control flow from native Tree-sitter nodes.

Fields are preferred to token positions. Differences between grammars live
in the body, branch and loop adapters below. Paths end at unsupported control
transfers, so later statements do not get a guessed incoming edge.
"""

from __future__ import annotations

from typing import NamedTuple

FLOW_LANGUAGES = frozenset(
    [
        "actionscript",
        "ada",
        "apex",
        "arduino",
        "bash",
        "c",
        "cpp",
        "csharp",
        "cuda",
        "d",
        "dart",
        "fortran",
        "gdscript",
        "glsl",
        "go",
        "hack",
        "hlsl",
        "ispc",
        "java",
        "javascript",
        "julia",
        "kotlin",
        "lua",
        "luau",
        "matlab",
        "nim",
        "nqc",
        "objc",
        "pascal",
        "perl",
        "php",
        "powershell",
        "qmljs",
        "r",
        "ruby",
        "rust",
        "scala",
        "solidity",
        "squirrel",
        "starlark",
        "swift",
        "tcl",
        "tsx",
        "typescript",
        "v",
        "zig",
    ]
)

# Only languages with an executable file body should chain top-level statements.
_SCRIPTS = {
    "bash",
    "csharp",
    "javascript",
    "julia",
    "lua",
    "luau",
    "matlab",
    "nim",
    "perl",
    "php",
    "powershell",
    "r",
    "ruby",
    "squirrel",
    "starlark",
    "swift",
    "tcl",
    "tsx",
    "typescript",
}
_BLOCKS = {
    "Block",
    "BlockExpr",
    "LabeledStatement",
    "LoopStatement",
    "Statement",
    "block",
    "block_statement",
    "body",
    "body_statement",
    "braced_expression",
    "braced_word",
    "colon_block",
    "compound_statement",
    "constructor_body",
    "control_structure_body",
    "do",
    "do_group",
    "else",
    "else_clause",
    "else_statement",
    "function_body",
    "global_statement",
    "handled_sequence_of_statements",
    "scope_statement",
    "script_block",
    "script_block_body",
    "statement",
    "statement_block",
    "statement_list",
    "statements",
    "then",
}
_BRANCH = {
    "IfStatement",
    "conditional_statement",
    "elif_clause",
    "else_if_clause",
    "elseif",
    "elseif_clause",
    "elseif_statement",
    "elsif",
    "elsif_statement_item",
    "if",
    "ifElse",
    "if_expression",
    "if_modifier",
    "if_statement",
    "unless",
    "unless_modifier",
}
_LOOPS = {
    "ForStatement",
    "WhileStatement",
    "c_style_for_statement",
    "do_loop_statement",
    "do_statement",
    "do_while_statement",
    "enhanced_for_statement",
    "for",
    "for_expression",
    "for_in_statement",
    "for_range_loop",
    "for_statement",
    "foreach",
    "foreach_statement",
    "loop_expression",
    "loop_statement",
    "repeat",
    "repeat_statement",
    "repeat_while_statement",
    "until",
    "while",
    "while_expression",
    "while_statement",
}
_DECLS = {
    "class",
    "class_declaration",
    "class_definition",
    "function_declaration",
    "function_definition",
    "function_item",
    "function_statement",
    "generator_function_declaration",
    "import_declaration",
    "import_statement",
    "interface_declaration",
    "internal_procedures",
    "kBegin",
    "kEnd",
    "local_function_statement",
    "method",
    "package_clause",
    "php_tag",
    "proc_declaration",
    "procedure",
    "singleton_method",
    "struct_declaration",
    "subroutine_declaration_statement",
    "type_alias_declaration",
    "using_directive",
}
_UNSUPPORTED = {
    "begin_statement",
    "case",
    "case_expression",
    "case_statement",
    "catch_clause",
    "defer_statement",
    "ensure",
    "exception_handler",
    "go_to_statement",
    "goto_expression",
    "goto_statement",
    "guard_statement",
    "labeled_expression",
    "labeled_statement",
    "match",
    "preproc_elif",
    "preproc_if",
    "preproc_ifdef",
    "redo",
    "rescue",
    "retry",
    "select_statement",
    "stop_statement",
    "switch",
    "trap_statement",
    "try",
    "yield_break_statement",
}
_JUMPS = {
    **dict.fromkeys(
        ("return", "return_statement", "return_expression", "simple_return_statement"), "return"
    ),
    **dict.fromkeys(
        ("throw", "throw_statement", "throw_expression", "raise_statement", "revert_statement"),
        "raise",
    ),
    **dict.fromkeys(("break", "break_statement", "break_expression"), "break"),
    **dict.fromkeys(("continue", "continue_statement", "continue_expression", "next"), "continue"),
}


class _Tail(NamedTuple):
    source: str
    kind: str = "next"
    label: str = ""


def _merge(dest, other):
    for kind, tails in other.items():
        if tails:
            dest.setdefault(kind, []).extend(tails)
    return dest


def _field(node, *names):
    for name in names:
        child = node.child_by_field_name(name)
        if child is not None:
            return child
    return None


def _children(node):
    return [c for c in node.named_children if not c.is_extra and "comment" not in c.type]


def _child(node, *types):
    return next((c for c in node.named_children if c.type in types), None)


def _line(node):
    return node.start_point.row + 1


def _end(node):
    return max(_line(node), node.end_point.row + bool(node.end_point.column))


def _text(node):
    return " ".join(node.text[:320].decode("utf-8", errors="ignore").split())


def _truth(expr, lang):
    """Only suppress an arm for literal conditions known to the grammar."""
    while (
        expr.type in {"parenthesized_expression", "condition_clause"}
        and expr.named_child_count == 1
    ):
        expr = expr.named_child(0)
    if expr.type in {"true", "false", "boolean_literal", "boolean", "bool_literal"}:
        value = _text(expr).lower()
        if value in {"true", "false"}:
            return value == "true"
    if (
        lang
        in {
            "javascript",
            "typescript",
            "tsx",
            "c",
            "cpp",
            "php",
            "objc",
            "arduino",
            "cuda",
            "ispc",
            "nqc",
        }
        and expr.type in {"number", "number_literal", "integer"}
        and expr.text in {b"0", b"1"}
    ):
        return expr.text == b"1"
    return None


def _function_body(node, lang):
    if lang == "fortran":
        return node
    if lang == "ada":
        return _child(node, "handled_sequence_of_statements")
    if lang == "dart" and node.type == "function_signature":
        if node.parent and node.parent.type == "method_signature":
            node = node.parent
        sibling = node.next_named_sibling
        while sibling and sibling.is_extra:
            sibling = sibling.next_named_sibling
        return sibling if sibling and sibling.type == "function_body" else None
    if lang == "zig" and node.type == "FnProto":
        return _child(node.parent, "Block")
    return _field(node, "body") or _child(
        node, "function_body", "script_block", "block", "compound_statement", "Block"
    )


def _jump(node, lang):
    if node.type in _JUMPS:
        return _JUMPS[node.type]
    if lang == "fortran" and node.type == "keyword_statement":
        word = _text(node).lower().split()[0]
        return {"cycle": "continue", "return": "return", "exit": "break", "continue": None}.get(
            word, "unresolved"
        )
    if lang == "ada" and node.type == "exit_statement":
        return "break"
    if lang == "pascal" and node.type == "statement" and (target := node.named_child(0)):
        target = _field(target, "entity") or target
        return {
            "break": "break",
            "continue": "continue",
            "exit": "return",
            "halt": "unresolved",
        }.get(_text(target).lower())
    if lang == "r" and node.type == "call":
        target = _field(node, "function")
        return "return" if target and target.type == "return" else None
    if node.type in {
        "jump_expression",
        "control_transfer_statement",
        "flow_control_statement",
        "loopex_expression",
    } or (lang == "zig" and node.type == "AssignExpr"):
        token = node.child(0)
        if token:
            key = _text(token).lower()
            if key in ("return", "throw", "continue", "break", "next", "last"):
                return "break" if key == "last" else _JUMPS[key]
            if node.type != "AssignExpr":
                return "unresolved"
    if lang in {"bash", "tcl"} and node.type == "command":
        name = _field(node, "name")
        if (
            lang == "tcl"
            and name
            and _text(name) in {"for", "switch", "try", "catch", "error", "eval"}
        ):
            return "unresolved"
        if name and _text(name) in {"return", "break", "continue"}:
            return _text(name)
        if name and _text(name) in {"exit", "exec"}:
            return "unresolved"
    return None


def _empty(warning):
    return {"nodes": [], "edges": [], "warnings": [warning]}


class _Graph:
    def __init__(self, path, lang, scope):
        self.path = path
        self.lang = lang
        self.start = _line(scope)
        self.end = _end(scope)
        self.prefix = f"flow:{path}:{scope.start_byte}:"
        self.nodes = []
        self.edges = []
        self.warnings = []

    def add(self, incoming, kind, label, line, end=None, detail=""):
        uid = self.prefix + str(len(self.nodes))
        node = {
            "id": uid,
            "file": self.path,
            "line": line,
            "end": end or line,
            "kind": kind,
            "label": label if len(label) <= 74 else label[:73] + "…",
        }
        if detail:
            node["detail"] = detail
        self.nodes.append(node)
        self.connect(incoming, uid)
        return uid

    def connect(self, incoming, target):
        for tail in incoming:
            edge = {"source": tail.source, "target": target, "kind": tail.kind}
            if tail.label:
                edge["label"] = tail.label
            self.edges.append(edge)

    def unresolved(self, node, incoming):
        note = f"Line {_line(node)}: flow stops at this {node.type.replace('_', ' ')}. Inspect Syntax for its contents."
        self.warnings.append(note)
        self.add(incoming, "unresolved", _text(node), _line(node), _end(node), note)
        return {}

    def suite(self, statements, incoming):
        paths = {"next": incoming}
        for item in statements:
            if not paths.get("next"):
                break
            if item.type in _DECLS or item.type == "empty_statement":
                continue
            _merge(paths, self.statement(item, paths.pop("next")))
        return paths

    def statement(self, item, incoming):
        # Rust wraps expressions (including loops and returns) in statements.
        if (
            item.type == "expression_statement"
            and self.lang in {"rust", "perl", "php"}
            and item.named_child_count == 1
        ):
            item = item.named_child(0)
        kind = item.type
        if kind in _BLOCKS and not (kind == "statement" and self.lang == "pascal"):
            return self.suite(_children(item), incoming)
        if kind in _BRANCH:
            return self.branch(item, incoming)
        if kind in _LOOPS:
            return self.loop(item, incoming)
        if kind in _UNSUPPORTED or kind.startswith(("try_", "switch_", "match_", "when_", "goto_")):
            return self.unresolved(item, incoming)
        jump = _jump(item, self.lang)
        # Labelled, multi-level and value-carrying jumps must not silently
        # land at the nearest loop.
        if jump in {"break", "continue"} and _text(item).rstrip(";").strip().lower() not in {
            "break",
            "continue",
            "next",
            "last",
            "exit",
            "cycle",
        }:
            jump = "unresolved"
        if jump == "unresolved":
            return self.unresolved(item, incoming)
        if not jump and self.has_transfer(item):
            return self.unresolved(item, incoming)
        uid = self.add(incoming, jump or "statement", _text(item), _line(item), _end(item))
        if jump:
            return {jump: [_Tail(uid, jump, jump.title())]}
        return {"next": [_Tail(uid)]}

    def has_transfer(self, item):
        """Hidden jumps (e.g. a return inside a match) forbid straight-line flow."""
        stack = _children(item)
        while stack:
            child = stack.pop()
            if child.type in _DECLS or child.type in {
                "arrow_function",
                "function_expression",
                "lambda_literal",
                "closure_expression",
            }:
                continue
            if _jump(child, self.lang) or child.type in _UNSUPPORTED:
                return True
            stack.extend(_children(child))
        return False

    def branch(self, item, incoming, remaining=()):
        condition = _field(item, "condition") or _child(item, "if_condition", "IfPrefix")
        then = _field(item, "consequence", "body", "block")
        yes = [then] if then else []
        alternatives = list(item.children_by_field_name("alternative"))
        children = _children(item)

        if self.lang == "fortran":
            condition = _child(item, "parenthesized_expression")
            alternatives = [c for c in children if c.type in {"elseif_clause", "else_clause"}]
            yes = [
                c
                for c in children
                if c != condition and c not in alternatives and c.type != "end_if_statement"
            ]
        elif self.lang == "ada":
            yes = list(item.children_by_field_name("statements"))
            alternatives = [c for c in children if c.type == "elsif_statement_item"]
            alternatives.extend(item.children_by_field_name("else_statements"))
        elif self.lang == "pascal":
            yes = list(item.children_by_field_name("then"))
            alternatives = list(item.children_by_field_name("else"))
        elif self.lang == "swift":
            # Swift's 'else' is a standalone marker, not the else body.
            pivot = next((i for i, c in enumerate(children) if c.type == "else"), len(children))
            yes = [c for c in children[:pivot] if c.type == "statements"]
            alternatives = children[pivot + 1 :]
        elif self.lang == "bash":
            pivot = next((c for c in item.children if c.type == "then"), None)
            if not pivot:
                return self.unresolved(item, incoming)
            tests = [c for c in children if c.end_byte <= pivot.start_byte]
            if len(tests) != 1:
                return self.unresolved(item, incoming)
            condition = tests[0]
            alternatives = [c for c in children if c.type in {"elif_clause", "else_clause"}]
            yes = [c for c in children if c.start_byte >= pivot.end_byte and c not in alternatives]
        elif self.lang == "zig":
            yes, alternatives = children[1:2], children[2:]
        elif self.lang == "powershell":
            yes = [c for c in children if c.type == "statement_block"]
            clauses = _child(item, "elseif_clauses")
            alternatives = (_children(clauses) if clauses else []) + [
                c for c in children if c.type == "else_clause"
            ]
        elif self.lang == "perl":
            alternatives = [c for c in children if c.type in {"elsif", "else"}]
        elif self.lang == "dart" and not condition:
            condition = children[0] if children else None
        elif self.lang in {"matlab", "julia"}:
            yes = [c for c in children if c.type == "block"]
            alternatives = [c for c in children if c.type in {"elseif_clause", "else_clause"}]
        if condition is None or (
            not yes and self.lang not in {"swift", "lua", "luau", "julia", "matlab"}
        ):
            return self.unresolved(item, incoming)
        init = _field(item, "initializer")
        if init:
            incoming = [
                _Tail(self.add(incoming, "statement", _text(init), _line(init), _end(init)))
            ]
        inverted = item.type in {"unless", "unless_modifier"} or item.child(0).type == "unless"
        prefix = "unless" if inverted else "if"
        text = _text(condition)
        if self.lang == "swift" and len(item.children_by_field_name("condition")) > 1:
            text = _text(item).partition("{")[0].removeprefix("if ").strip()
        label = text if condition.type == "IfPrefix" else f"{prefix} {text}"
        test = self.add(incoming, "condition", label, _line(item), _end(condition))
        truth = _truth(condition, self.lang)
        if inverted and truth is not None:
            truth = not truth
        passed = [] if truth is False else [_Tail(test, "true", "True")]
        failed = [] if truth is True else [_Tail(test, "false", "False")]
        paths = self.suite(yes, passed)
        # PHP/Lua elsif clauses are siblings. JS and Ruby nest the next test.
        tail = [*alternatives, *remaining]
        if failed and tail and tail[0].type in _BRANCH:
            return _merge(paths, self.branch(tail[0], failed, tail[1:]))
        return _merge(paths, self.suite(tail, failed))

    def loop(self, item, incoming):
        body = _field(item, "body") or _child(
            item,
            "statement_block",
            "control_structure_body",
            "statements",
            "block",
            "compound_statement",
            "BlockExpr",
        )
        if not body and self.lang == "squirrel":
            body = item.named_child(item.named_child_count - 1) if item.named_child_count else None
        if self.lang == "tcl":
            body = _child(item, "braced_word")
        statements = [body] if body else []
        if self.lang == "fortran":
            statements = [
                c
                for c in _children(item)
                if c.type
                not in {"loop_control_expression", "while_statement", "end_do_loop_statement"}
            ]
            body = next(iter(statements), None)
        elif self.lang == "ada":
            statements = list(item.children_by_field_name("statements"))
            body = next(iter(statements), None)
        if not body and self.lang not in {"lua", "luau", "swift", "julia", "matlab"}:
            return self.unresolved(item, incoming)
        if _field(item, "alternative") or _child(item, "else_clause", "else"):
            return self.unresolved(item, incoming)
        header = _child(item, "for_clause", "for_loop_parts", "ForPrefix", "WhilePrefix") or item
        condition = _field(header, "condition", "test", "for_condition") or _child(
            header, "if_condition"
        )
        if self.lang == "tcl":
            condition = _child(item, "expr")
        if self.lang == "fortran" and (test := _child(item, "while_statement")):
            condition = _child(test, "parenthesized_expression")
        if self.lang == "ada" and (scheme := _child(item, "iteration_scheme")):
            condition = _field(scheme, "condition")
        if self.lang == "zig" and header.type == "WhilePrefix":
            condition = header.named_child(0)
        if self.lang == "kotlin" and not condition and "while" in item.type:
            condition = next((c for c in _children(item) if c != body), None)
        if self.lang in {"go", "v"} and header == item:
            condition = next(
                (
                    c
                    for c in _children(item)
                    if c != body and c.type not in {"range_clause", "for_in_operator"}
                ),
                None,
            )

        after = item.type in {
            "do_statement",
            "do_while_statement",
            "repeat_while_statement",
            "repeat",
        } or (item.type == "repeat_statement" and self.lang in {"lua", "luau"})
        if after:
            if not condition:
                return self.unresolved(item, incoming)
            return self.post_test(item, statements, condition, incoming)

        # Traditional for loops run the initializer once and route continue
        # through the update. Range loops and collection loops have no update.
        initial = _field(header, "initializer", "initialize", "initial", "init", "for_initializer")
        if initial and initial.is_named and initial.type != "empty_statement":
            incoming = [
                _Tail(
                    self.add(incoming, "statement", _text(initial), _line(initial), _end(initial))
                )
            ]
        updates = [
            c
            for name in ("increment", "update", "step", "for_iterator")
            for c in header.children_by_field_name(name)
        ]
        if self.lang == "zig" and (update := _child(header, "WhileContinueExpr")):
            updates.append(update)
        if condition and condition.type == "empty_statement":
            condition = None
        forever = item.type in {"loop_expression", "repeat_statement"}
        if self.lang == "ada":
            forever = not _child(item, "iteration_scheme")
        if self.lang == "fortran":
            forever = not _child(item, "loop_control_expression", "while_statement")
        if item.type in {"for_statement", "c_style_for_statement"} and condition is None:
            forever = (
                self.lang
                in {
                    "javascript",
                    "typescript",
                    "tsx",
                    "c",
                    "cpp",
                    "csharp",
                    "java",
                    "php",
                    "cuda",
                    "glsl",
                    "hlsl",
                    "arduino",
                    "apex",
                    "powershell",
                    "ispc",
                    "nqc",
                    "d",
                }
                or item.type == "c_style_for_statement"
                or (
                    self.lang in {"go", "v"} and not _child(item, "range_clause", "for_in_operator")
                )
                or (self.lang == "dart" and not _field(header, "value"))
            )
        if not condition and "while" in item.type.lower():
            return self.unresolved(item, incoming)
        inverted = item.type == "until" or item.child(0).type == "until"
        truth = True if forever else _truth(condition, self.lang) if condition else None
        if inverted and truth is not None:
            truth = not truth
        header_text = item.text[: body.start_byte - item.start_byte] if body else item.text
        header_text = header_text.rstrip(b"{ \t\r\n")
        label = " ".join(header_text.decode().split()) or item.type
        end = _line(item) + header_text.count(b"\n")
        uid = self.add(incoming, "loop", label, _line(item), end)
        enter, leave = (
            (("true", "True"), ("false", "False"))
            if condition
            else (("iterate", "Next"), ("done", "Done"))
        )
        paths = self.suite(statements, [] if truth is False else [_Tail(uid, *enter)])
        back = paths.pop("next", [])
        continues = paths.pop("continue", [])
        if updates and (back or continues):
            update = self.add(
                back + continues,
                "statement",
                ", ".join(map(_text, updates)),
                _line(updates[0]),
                _end(updates[-1]),
            )
            back, continues = [_Tail(update)], []
        self.connect(continues, uid)
        self.connect([_Tail(t.source, "back", t.label or "Back") for t in back], uid)
        if truth is not True:
            paths.setdefault("next", []).append(_Tail(uid, *leave))
        return _merge(paths, {"next": paths.pop("break", [])})

    def post_test(self, item, statements, condition, incoming):
        until = item.type in {"repeat_statement", "repeat"}
        start = self.add(incoming, "statement", _text(item.child(0)), _line(item))
        paths = self.suite(statements, [_Tail(start)])
        reaching = paths.pop("next", []) + paths.pop("continue", [])
        if reaching:
            label = ("until " if until else "while ") + _text(condition)
            test = self.add(reaching, "loop", label, _line(condition), _end(condition))
            truth = _truth(condition, self.lang)
            if truth is None or truth != until:
                self.connect([_Tail(test, "back", "False" if until else "True")], start)
            if truth is None or truth == until:
                paths["next"] = [
                    _Tail(test, "true", "True") if until else _Tail(test, "false", "False")
                ]
        return _merge(paths, {"next": paths.pop("break", [])})

    def run(self, label, statements, implicit_return=False):
        entry = self.add([], "entry", label, self.start)
        if implicit_return:
            expr = statements[0]
            result = self.add(
                [_Tail(entry)],
                "return",
                _text(expr),
                _line(expr),
                _end(expr),
                "The arrow function returns the value of this expression.",
            )
            paths = {"return": [_Tail(result, "return", "Return")]}
        else:
            paths = self.suite(statements, [_Tail(entry)])
        if normal := paths.get("next", []) + paths.get("return", []):
            self.add(normal, "exit", "Exit", self.end)
        if raised := paths.get("raise", []):
            self.add(raised, "exit", "Exception", self.end)
        for key in ("break", "continue"):
            if paths.get(key):
                self.add(paths[key], "unresolved", f"{key.title()} outside loop", self.end)
        return {
            "nodes": self.nodes,
            "edges": self.edges,
            "warnings": list(dict.fromkeys(self.warnings)),
        }


def build_flow(scope, path: str, source: str, lang: str) -> dict:
    if lang not in FLOW_LANGUAGES:
        return _empty("No control-flow adapter for this grammar. Inspect Syntax instead.")
    if scope.has_error:
        return _empty("Fix the syntax error in this scope before tracing its flow.")
    graph = _Graph(path, lang, scope)
    if scope.parent is None:
        if lang not in _SCRIPTS:
            return _empty("Choose a function or method to inspect its flow.")
        statements = _children(scope)
        if lang == "powershell" and len(statements) == 1 and statements[0].type == "statement_list":
            statements = _children(statements[0])
        statements = [
            s
            for s in statements
            if s.type not in _DECLS and not (s.type == "export_statement" and _child(s, *_DECLS))
        ]
        if not statements:
            return _empty("No file-level statements. Choose a function or method.")
        return graph.run("Module", statements)
    body = _function_body(scope, lang)
    if body is None or body.has_error:
        return _empty("No complete function body was found for this scope.")
    graph.end = _end(body)
    if lang == "fortran":
        header = _child(scope, "function_statement", "subroutine_statement")
        name = _field(header, "name") if header else None
        statements = [c for c in _children(scope) if c != header and not c.type.startswith("end_")]
        return graph.run(f"{_text(name)}()" if name else "Function", statements)
    if scope.type in {"arrow_function", "function_expression", "generator_function"} or lang == "r":
        name = _field(scope.parent, "name", "key", "property", "left", "lhs") or _field(
            scope, "name"
        )
    elif lang == "zig" and (proto := _child(scope, "FnProto")):
        name = _field(proto, "function")
    elif lang == "julia" and (signature := _child(scope, "signature")):
        name = _child(signature, "call_expression") or signature
    elif lang == "ada" and (
        spec := _child(scope, "function_specification", "procedure_specification")
    ):
        name = _field(spec, "name")
    elif lang == "pascal" and (header := _field(scope, "header")):
        name = _field(header, "name")
    else:
        name = _field(scope, "name") or _child(
            scope, "simple_identifier", "function_name", "identifier"
        )
    if not name and (declarator := _field(scope, "declarator")):
        name = _field(declarator, "declarator")
    if not name and scope.parent:
        name = _field(scope.parent, "name", "lhs", "key")
    label = f"{_text(name).split('(')[0]}()" if name else "Function"
    implicit = scope.type == "arrow_function" and body.type != "statement_block"
    return graph.run(label, [body], implicit)
