"""Syntax-directed data access for the bundled programming grammars.

The parser has already done tokenization and grouping. Only explicit grammar
roles establish bindings. Variable nodes describe lexical names, not values
flowing along a particular execution path. Calls never imply writes.
"""

from __future__ import annotations

from collections import ChainMap


def _types(names):
    return frozenset(names.split())


DATA_LANGUAGES = _types("""
    javascript typescript tsx java c cpp csharp go rust kotlin swift php ruby dart
    scala bash powershell lua luau r julia zig gdscript starlark objc cuda arduino
    glsl hlsl solidity actionscript apex d v hack squirrel perl gleam matlab
    fortran ispc nqc qmljs nim
""")
_IMPLICIT = _types("php ruby r julia bash powershell starlark matlab hack")
_FLAT_SCOPE = _types("php ruby r bash powershell starlark matlab hack fortran")
_JS = _types("javascript typescript tsx qmljs")
_NAMES = _types("""
    identifier simple_identifier IDENTIFIER shorthand_property_identifier
    shorthand_property_identifier_pattern variable_name special_variable_name variable
""")
_FUNCTIONS = _types("""
    method method_definition method_declaration singleton_method function function_declaration
    function_definition function_item function_expression function_literal generator_function
    generator_function_declaration arrow_function function_signature method_signature
    constructor_declaration closure_expression arrow_function_expression anonymous_function
    lambda lambda_expression lambda_literal function_statement local_function_statement
    subroutine subroutine_declaration_statement class class_declaration class_definition
    class_specifier class_implementation interface_declaration object_declaration
    enum_declaration struct_item impl_item trait_item record_declaration contract_declaration
    do_block func_literal FnProto proc_declaration
""")
_BLOCKS = _types("""
    statement_block block compound_statement block_statement braced_expression body body_statement
    statements statement_list control_structure_body function_body else_clause elif_clause
    do then do_group script_block script_block_body Block BlockExpr declaration_list
""")
_PARAM_LIST = _types("""
    parameter_list formal_parameters parameters formal_parameter_list method_parameters
    function_value_parameters function_parameters function_arguments ParamDeclList
    parameter_declaration_list
""")
_PARAM = _types("""
    parameter required_parameter optional_parameter formal_parameter parameter_declaration
    variadic_parameter_declaration simple_parameter script_parameter method_parameter
    optional_parameter_declaration typed_parameter default_parameter keyword_parameter
    function_parameter variadic_parameter ParamDecl typed_expression
""")
_IGNORE = _types("""
    comment line_comment block_comment doc_comment hash_bang_line shebang
    import_statement import_declaration using_directive use_declaration package_clause
    package_declaration namespace_use_declaration require_statement export_clause type
    type_hint type_specifier type_annotation type_alias_declaration type_declaration
    type_expression ui_import ui_object_definition
    interface_body type_identifier type_parameters type_arguments type_name user_type
    declaration_specifiers method_type scoped_identifier qualified_identifier
    label labeled_statement goto_statement break_statement continue_statement
    param_block signature attribute_list modifiers decorator macro_invocation
    preproc_include preproc_def preproc_function_def jsx_opening_element_name
    jsx_closing_element jsx_text
""")
_DECLARATORS = _types("""
    variable_declarator init_declarator let_declaration val_definition var_definition
    initialized_variable_definition initialized_identifier variable_statement
    const_statement var_spec const_spec let VarDecl
""")
_ASSIGN = _types("""
    assignment assignment_expression assignment_statement augmented_assignment_expression
    augmented_assignment operator_assignment compound_assignment_expr
    compound_assignment_expression short_var_declaration variable_assignment update_statement
""")
_INCREMENT = _types("""
    inc_statement dec_statement update_expression postfix_unary_expression
    prefix_unary_expression postfix_expression prefix_expression post_increment_expression
    post_decrement_expression pre_increment_expression pre_decrement_expression unary_expression
""")
_LOOPS = _types("""
    for_statement for_in_statement enhanced_for_statement foreach_statement for_range_loop
    for_expression for while_statement while_expression while do_statement until_statement
    loop_expression ForStatement WhileStatement
""")
_LOOP_PARTS = _types("""
    for_clause range_clause for_loop_parts for_generic_clause
    for_numeric_clause for_binding enumerator enumerators ForPrefix
""")
_CONDITIONS = _types("""
    if_statement if_expression if unless elseif_statement else_if_clause guard_statement
    switch_statement switch_expression switch_case match_expression match_arm IfStatement
""")
_MEMBERS = _types("""
    field_expression field_access member_expression member_access_expression
    navigation_expression selector_expression dot_index_expression method_index_expression
    member_call_expression optional_member_expression attribute extract_operator
""")
_INDEX = _types("""
    subscript_expression index_expression element_access_expression array_access
    subscript bracket_index_expression subset subset2
""")
_CALLS = _types("""
    call_expression call method_invocation function_call invocation_expression
    function_call_expression object_creation_expression new_expression
""")
_PATTERNS = _types("""
    array_pattern object_pattern tuple_pattern slice_pattern structured_binding_declarator
    rest_pattern list_pattern variable_list expression_list left_assignment_list
    multi_variable_declaration variable_declaration multi_variable_pattern tuple_expression
    pattern mutable_pattern ref_pattern reference_pattern symbol_declaration_list
""")
_WRAPPERS = _types("""
    parenthesized_expression pointer_declarator reference_declarator array_declarator
    parenthesized_declarator directly_assignable_expression assignable_expression expression
    mutable_expression SuffixExpr ErrorUnionExpr left_assignment_expression
    logical_expression bitwise_expression comparison_expression additive_expression
    multiplicative_expression format_expression range_expression array_literal_expression
""")


def _field(node, *roles):
    for role in roles:
        child = node.child_by_field_name(role)
        if child is not None:
            return child
    return None


def _first(node, *types):
    return next((c for c in node.named_children if c.type in types), None)


def _children(node):
    return [c for c in node.named_children if c.type not in _IGNORE]


def _parameters(scope, body, lang):
    """Only walk signature containers. Never mine a function's body for parameters."""
    if lang == "fortran":
        scope = _first(scope, "function_statement", "subroutine_statement") or scope
    for child in scope.named_children:
        if child.type in _PARAM_LIST:
            yield from _children(child)
        elif child.type in _PARAM:
            yield child
        elif child.type in (
            "function_parameter_declaration",
            "function_declarator",
            "FnProto",
            "pointer_declarator",
            "reference_declarator",
        ):
            yield from _parameters(child, None, lang)
        elif child.type == "signature" and lang == "julia":
            call = _first(child, "call_expression")
            args = _first(call, "argument_list") if call else None
            if args:
                yield from _children(args)
    if arg := _field(scope, "parameter"):
        yield arg
    if lang == "powershell" and body and (params := _first(body, "param_block")):
        yield from _parameters(params, None, lang)


def _body(scope, lang):
    if scope.parent is None:
        return scope
    if lang == "dart" and scope.type == "function_signature":
        signature = scope.parent if scope.parent.type == "method_signature" else scope
        after = signature.next_named_sibling
        return after if after and after.type == "function_body" else None
    if lang == "fortran":
        return scope
    if lang == "zig" and scope.type == "FnProto":
        return _first(scope.parent, "Block")
    return _field(scope, "body") or _first(scope, *_BLOCKS)


class _Access:
    def __init__(self, scope, path, source, lang):
        self.lang = lang
        self.path = path
        self.source = source.encode("utf-8")
        self.prefix = f"data:{path}:{scope.start_byte}:"
        self.env = ChainMap()
        self.unbound = {}
        self.names = {}
        self.statements = {}
        self.edges = {}
        self.warnings = set()

    def text(self, node, end=None):
        stop = (end or node).end_byte
        raw = self.source[node.start_byte : min(stop, node.start_byte + 450)]
        text = " ".join(raw.decode("utf-8", "ignore").split())
        return text if len(text) <= 100 and stop - node.start_byte <= 450 else text[:99] + "…"

    def node(self, uid, kind, label, origin, end=None):
        last = (end or origin).end_point
        line = origin.start_point.row + 1
        return {
            "id": uid,
            "kind": kind,
            "label": label,
            "file": self.path,
            "line": line,
            "end": max(line, last.row + int(last.column > 0)),
        }

    def statement(self, origin, kind="statement", end=None):
        uid = f"{self.prefix}s:{origin.start_byte}"
        if uid not in self.statements:
            self.statements[uid] = self.node(uid, kind, self.text(origin, end), origin, end)
        return self.statements[uid]

    def reference(self, stmt, node, status="dynamic"):
        stmt.setdefault("references", []).append(
            {"label": self.text(node), "line": node.start_point.row + 1, "status": status}
        )

    def is_name(self, node):
        if self.lang == "rust" and node.type == "self":
            return True
        if self.lang == "perl":
            return node.type in ("scalar", "array", "hash") and _first(node, "varname")
        if self.lang in ("php", "hack", "powershell", "bash"):
            return node.type in ("variable", "variable_name", "special_variable_name")
        return node.type in _NAMES or (self.lang == "gdscript" and node.type == "name")

    def key(self, node):
        name = node.text.decode("utf-8")
        return name.casefold() if self.lang in ("powershell", "fortran") else name

    def access(self, node, stmt, role, *, outer=False):
        name = self.key(node)
        if not name or (name == "_" and self.lang in ("go", "rust", "v", "swift", "zig")):
            return
        holder = self.env.maps[-1 if outer else 0]
        binding = self.env.get(name)
        if (
            self.lang == "bash"
            and role == "reads"
            and not binding
            and (name.isdigit() or name in ("@", "*"))
        ):
            self.access(node, None, "parameter", outer=True)
            binding = self.env[name]
            binding["label"] = "$" + binding["label"]
            binding["detail"] = "Positional input, shown at its first use"
        if role == "short":
            role = "modifies" if name in holder else "defines"
        if role == "writes":
            if binding:
                role = "modifies"
            elif self.lang in _IMPLICIT:
                role = "defines"
        if role in ("defines", "parameter"):
            if self.lang == "fortran" and binding and binding["kind"] == "parameter":
                return
            uid = f"{self.prefix}v:{node.start_byte}"
            kind = "parameter" if role == "parameter" else "variable"
            binding = self.node(uid, kind, self.text(node), node)
            binding["detail"] = "Parameter" if role == "parameter" else "Lexical binding"
            holder[name] = self.names[uid] = binding
            if role == "parameter":
                return
        elif not binding:
            if name not in self.unbound:
                uid = f"{self.prefix}u:{node.start_byte}"
                slot = self.node(uid, "unresolved", self.text(node), node)
                slot["detail"] = "No unambiguous binding found in this scope"
                self.unbound[name] = self.names[uid] = slot
            binding = self.unbound[name]
        src, dst = stmt["id"], binding["id"]
        if role == "reads":
            src, dst = dst, src
        self.edges.setdefault(
            (src, dst, role),
            {
                "source": src,
                "target": dst,
                "kind": role,
                "label": role,
                "line": node.start_point.row + 1,
            },
        )

    def target(self, node, stmt, role="defines", outer=False):
        """Follow binding patterns without treating property names as local writes."""
        if not node:
            return
        t = node.type
        if self.is_name(node):
            if role == "compound":
                self.access(node, stmt, "reads")
                role = "modifies"
            self.access(node, stmt, role, outer=outer)
            return
        children = _children(node)
        if t == "self_parameter":
            self.target(_first(node, "self"), stmt, role, outer)
        elif t == "symbol_declaration":
            self.target(_field(node, "name"), stmt, role, outer)
        elif t in _PARAM:
            if self.lang in _JS and (default := _field(node, "value")):
                self.walk(default, stmt or self.statement(node))
            candidates = node.children_by_field_name("name") or [
                _field(node, "pattern", "declarator", "parameter")
                or _first(node, "symbol_declaration_list")
                or next((c for c in children if self.is_name(c)), None)
            ]
            for c in candidates:
                if c and (self.is_name(c) or c.type in _PATTERNS | _WRAPPERS):
                    self.target(c, stmt, role, outer)
        elif t in ("pair_pattern", "assignment_pattern", "object_assignment_pattern"):
            if default := _field(node, "right"):
                self.walk(default, stmt or self.statement(node))
            self.target(_field(node, "left", "value"), stmt, role, outer)
        elif t == "array_declarator":
            self.target(_field(node, "declarator"), stmt, role, outer)
        elif (t in _WRAPPERS or (self.lang == "powershell" and t == "unary_expression")) and len(
            children
        ) == 1:
            self.target(children[0], stmt, role, outer)
        elif t in _PATTERNS or t == "PtrListPayload":
            for c in children:
                self.target(c, stmt, role, outer)
        elif t == "function_declarator":
            return  # Prototype, not a local variable.
        elif stmt is not None:
            self.reference(stmt, node)
            self.walk(node, stmt, indirect=True)

    def declaration(self, node, stmt):
        t = node.type
        targets = node.children_by_field_name("name")
        if not targets:
            dest = _field(node, "declarator", "pattern", "variable_type_function")
            if not dest and self.lang == "nim":
                dest = _first(node, "symbol_declaration_list")
            if not dest and t == "property_declaration":
                dest = _first(node, "variable_declaration", "multi_variable_declaration")
            if not dest and t in (
                "local_declaration",
                "declarator",
                "variable_declaration_statement",
            ):
                dest = _first(
                    node, "identifier", "variable_declaration", "variable_declaration_tuple"
                )
            targets = [dest] if dest else []
        if not targets:
            self.reference(stmt, node, "unresolved")
            return
        outer = self.lang in _JS and node.parent and node.parent.type == "variable_declaration"
        for child in _children(node):
            if child not in targets and child.type not in (
                "binding_pattern_kind",
                "value_binding_pattern",
            ):
                self.walk(child, stmt)
        for target in targets:
            self.target(target, stmt, "short" if outer else "defines", outer=outer)

    def assignment(self, node, stmt):
        """Return False when a grammar uses the same node for non-assignment operators."""
        children = _children(node)
        if len(children) < 2:
            return False
        left = _field(node, "left", "lhs", "target", "name") or children[0]
        right = _field(node, "right", "rhs", "result", "value") or children[-1]
        operator = _field(node, "operator")
        op = (
            operator.text
            if operator
            else b"".join(
                c.text
                for c in node.children
                if c.start_byte >= left.end_byte
                and c.end_byte <= right.start_byte
                and c.type not in _IGNORE
            )
        )
        if node.type not in _ASSIGN and op not in (
            b"=",
            b"+=",
            b"-=",
            b"*=",
            b"/=",
            b"%=",
            b"&=",
            b"|=",
            b"^=",
            b"<<=",
            b">>=",
            b"??=",
        ):
            if self.lang == "r" and op == b"->":
                left, right = right, left
            elif self.lang != "r" or op != b"<-":
                return False
        if node.type == "short_var_declaration":
            role = "short"
        elif self.lang in ("lua", "luau", "perl") and (
            left.type == "variable_declaration" or node.parent.type == "variable_declaration"
        ):
            role = "defines"
        elif op in (b"=", b"<-", b"->", b":="):
            role = "writes"
        else:
            role = "compound"
        self.walk(right, stmt)
        self.target(left, stmt, role)
        return True

    def control(self, node, stmt=None):
        t = node.type
        loop = t in _LOOPS or t in _LOOP_PARTS
        body = _field(node, "body", "consequence")
        children = _children(node)
        if body is None:
            body = next((c for c in children if c.type in _BLOCKS), None)
        header = []
        for c in children:
            if c == body or (c.type in ("else_clause", "elif_clause")):
                break
            header.append(c)
        if self.lang == "bash" and not loop and header:
            header = [_field(node, "condition") or header[0]]
        if t in ("ForStatement", "IfStatement", "WhileStatement"):
            header = children[:1]
        new_scope = self.lang not in _FLAT_SCOPE and t not in _LOOP_PARTS
        if new_scope:
            self.env = self.env.new_child()
        if header:
            end = header[-1]
            after = end.next_sibling
            if after and after.type == ")":
                end = after
            if not stmt or t not in _LOOP_PARTS:
                stmt = self.statement(node, "loop" if loop else "condition", end)
            target = None
            role = "defines"
            outer = False
            if t in (
                "for_in_statement",
                "range_clause",
                "for_range_loop",
                "enhanced_for_statement",
                "foreach_statement",
                "for_expression",
                "for",
                "for_statement",
                "for_loop_parts",
                "for_generic_clause",
                "for_numeric_clause",
                "for_binding",
                "enumerator",
                "ForPrefix",
            ):
                target = _field(node, "left", "name", "declarator", "pattern", "item", "variable")
                if self.lang == "zig":
                    target = _first(node, "PtrListPayload")
                elif self.lang == "kotlin":
                    target = _first(node, "variable_declaration", "multi_variable_declaration")
                elif self.lang == "php" and len(header) > 1:
                    target = header[-1]
                    role = "writes"
                elif self.lang in ("powershell", "lua", "luau", "julia", "scala") and t in (
                    "foreach_statement",
                    "for_generic_clause",
                    "for_numeric_clause",
                    "for_binding",
                    "enumerator",
                ):
                    target = header[0]
                if t == "for_in_statement" and self.lang in _JS:
                    if not any(c.type in ("var", "const", "let") for c in node.children):
                        role = "writes"
                    outer = any(c.type == "var" for c in node.children)
                if t == "range_clause" and not any(c.type == ":=" for c in node.children):
                    role = "writes"
            for child in header:
                if child != target:
                    self.walk(child, stmt)
            if target:
                self.target(target, stmt, role, outer)
        for child in children[len(header) :]:
            self.walk(child)
        if new_scope:
            self.env = self.env.parents

    def catch(self, node):
        body = _field(node, "body") or _first(node, *_BLOCKS)
        declaration = _first(node, "catch_declaration", "catch_formal_parameter") or node
        target = _field(declaration, "name", "parameter")
        if self.lang == "kotlin":
            target = _first(node, "simple_identifier")
        if params := _field(node, "parameters"):
            target = _first(params, "parameter_declaration")
        if self.lang not in _FLAT_SCOPE:
            self.env = self.env.new_child()
        if target:
            role = "writes" if self.lang == "php" else "defines"
            self.target(target, self.statement(node, end=target), role)
        self.walk(body)
        if self.lang not in _FLAT_SCOPE:
            self.env = self.env.parents

    def walk(self, node, stmt=None, indirect=False):
        if node is None:
            return
        t = node.type
        if t in _IGNORE or t in _FUNCTIONS or t in _PARAM_LIST:
            return
        if node.is_error or node.is_missing:
            self.warnings.add("Names inside parser errors were skipped.")
            return
        if t in _BLOCKS:
            if self.lang == "dart" and t == "function_body" and node != self.body:
                return
            # In Go the explicit block owns its statement list's environment.
            local = self.lang not in _FLAT_SCOPE and node != self.body and t != "statement_list"
            if local:
                self.env = self.env.new_child()
            for child in node.named_children:
                self.walk(child)
            if local:
                self.env = self.env.parents
            return
        if t in _CONDITIONS or t in _LOOPS or t in _LOOP_PARTS:
            self.control(node, stmt)
            return
        if t in ("catch_clause", "catch_block"):
            self.catch(node)
            return
        if t in (
            "statement",
            "Statement",
            "global_statement",
            "export_statement",
            "declaration_list",
            "local_declaration_statement",
            "var_declaration",
            "const_declaration",
            "script_block_body",
        ):
            for child in node.named_children:
                self.walk(child)
            return
        if t == "expression_statement" and node.named_child_count == 1:
            self.walk(node.named_children[0])
            return
        if stmt is None:
            ret = t in ("return", "return_statement", "return_expression") or (
                t
                in (
                    "control_transfer_statement",
                    "jump_expression",
                    "flow_control_statement",
                    "call",
                    "AssignExpr",
                    "command",
                )
                and self.text(node).startswith("return")
            )
            stmt = self.statement(node, "return" if ret else "statement")
        if self.is_name(node):
            self.access(node, stmt, "reads")
            return
        if t in _DECLARATORS or t in (
            "property_declaration",
            "local_declaration",
            "declarator",
            "variable_declaration_statement",
        ):
            self.declaration(node, stmt)
            return
        if t == "variable_declaration" and (_field(node, "name") or self.lang == "nim"):
            self.declaration(node, stmt)
            return
        if t == "declaration" or (t == "variable_declaration" and self.lang == "fortran"):
            for child in node.children_by_field_name("declarator"):
                if child.type in ("init_declarator", "init_declaration"):
                    self.declaration(child, stmt)
                else:
                    self.target(child, stmt)
            return
        children = [c for c in _children(node) if c != _field(node, "type")]
        assignment_candidate = t in _ASSIGN or (t, self.lang) in (
            ("binary_expression", "hack"),
            ("binary_expression", "bash"),
            ("binary_operator", "r"),
            ("infix_expression", "scala"),
            ("infix_expression", "nim"),
            ("AssignExpr", "zig"),
            ("update_expression", "squirrel"),
        )
        if assignment_candidate and self.assignment(node, stmt):
            return
        if (
            t in _INCREMENT
            and children
            and any(
                c.type in ("++", "--")
                or (c.type in ("postfix_operator", "prefix_operator") and c.text in (b"++", b"--"))
                for c in node.children
            )
        ):
            self.target(_field(node, "argument") or children[0], stmt, "compound")
            return
        if t in _MEMBERS or t in _INDEX:
            if not indirect:
                self.reference(stmt, node)
            if t in _MEMBERS:
                if children:
                    self.walk(children[0], stmt)
                for child in children[1:]:
                    if child.type in ("arguments", "argument_list"):
                        self.walk(child, stmt)
                    elif child.type == "attribute_call":
                        self.walk(_field(child, "arguments"), stmt)
                return
        if t in ("navigation_suffix", "unconditional_assignable_selector"):
            self.reference(stmt, node)
            return
        if t in _CALLS:
            callee = _field(node, "function", "method", "constructor", "name")
            if not callee and self.lang in ("kotlin", "swift", "julia") and children:
                callee = children[0]
            if callee and self.is_name(callee):
                method = t == "method_invocation" or _field(node, "receiver") is not None
                local = self.key(callee) in self.env and not method
                if local:
                    self.access(callee, stmt, "reads")
                self.reference(stmt, callee, "dynamic" if local or method else "unresolved")
                children = [c for c in children if c != callee]
        if t in ("argument", "value_argument", "keyed_element", "pair", "field_initializer"):
            key = _field(node, "key", "name", "field")
            if key and key.type != "computed_property_name":
                children = [c for c in children if c != key]
        if t in ("jsx_opening_element", "jsx_self_closing_element"):
            children = [c for c in children if c != _field(node, "name")]
        for child in children:
            self.walk(child, stmt)

    def build(self, scope):
        self.body = _body(scope, self.lang)
        if self.body is None:
            return {
                "nodes": [],
                "edges": [],
                "warnings": ["No executable body found for this declaration."],
            }
        if scope.parent is not None:
            for parameter in _parameters(scope, self.body, self.lang):
                self.target(parameter, None, "parameter")
        if self.body == scope:
            for child in scope.named_children:
                if (
                    self.lang == "fortran"
                    and child.type.endswith("_statement")
                    and "function" in child.type
                ):
                    continue
                if self.lang == "zig" and child.type == "Decl" and _first(child, "FnProto"):
                    continue
                self.walk(child)
        else:
            self.walk(self.body)
        linked = {uid for source, target, _ in self.edges for uid in (source, target)}
        statements = [
            s for s in self.statements.values() if s["id"] in linked or s.get("references")
        ]
        return {
            "nodes": [*self.names.values(), *statements],
            "edges": list(self.edges.values()),
            "warnings": sorted(self.warnings),
        }


def build_data(scope, path: str, source: str, lang: str) -> dict:
    if lang not in DATA_LANGUAGES:
        return {
            "nodes": [],
            "edges": [],
            "warnings": ["Data analysis is unavailable for this grammar."],
        }
    return _Access(scope, path, source, lang).build(scope)
