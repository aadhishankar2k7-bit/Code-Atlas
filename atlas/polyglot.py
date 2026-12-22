"""Shared Tree-sitter front end. Grammar names are validated in catalog.py."""

import re
from collections import defaultdict
from pathlib import PurePosixPath

from tree_sitter_language_pack import get_parser

from .catalog import CATALOG

FUNCTIONS = {
    "function_declaration",
    "function_definition",
    "function_item",
    "function_statement",
    "generator_function_declaration",
    "local_function_statement",
    "subroutine_declaration_statement",
    "procedure_definition",
    "subprogram_body",
    "func_declaration",
    "proc_declaration",
    "fn_define",
    "user_defined_function",
}
METHODS = {
    "method_definition",
    "method_declaration",
    "constructor_declaration",
    "method_declaration_statement",
    "class_method_definition",
    "destructor_declaration",
    "singleton_method",
}
CLASSES = {
    "class_definition",
    "class_declaration",
    "abstract_class_declaration",
    "class_specifier",
    "class_implementation",
    "class_interface",
    "class_statement",
    "record_declaration",
    "contract_declaration",
    "object_definition",
    "object_declaration",
}
TYPES = {
    "interface_declaration",
    "interface_definition",
    "trait_definition",
    "trait_item",
    "trait_declaration",
    "type_alias_declaration",
    "struct_specifier",
    "enum_specifier",
    "enum_declaration",
    "enum_item",
    "enum_definition",
    "struct_item",
    "struct_definition",
    "struct_declaration",
    "union_specifier",
    "protocol_declaration",
}
JS = {"javascript", "tsx", "typescript", "qmljs"}
IDS = {
    "identifier",
    "simple_identifier",
    "field_identifier",
    "type_identifier",
    "name",
    "function_name",
    "property_identifier",
    "constant",
    "variable",
    "word",
    "lower_case_identifier",
    "IDENTIFIER",
}
MARKUP = {"html", "xml", "vue", "svelte", "astro", "heex"}


def read(node, limit=128):
    if node is None or node.end_byte - node.start_byte > 4096:
        return ""
    return " ".join(node.text.decode("utf-8", "replace").split())[:limit]


def child(node, *kinds):
    if node is not None:
        return next((part for part in node.named_children if part.type in kinds), None)


def field(node, *names):
    if node is not None:
        for name in names:
            res = node.child_by_field_name(name)
            if res is not None:
                return res
    return None


def lines(node):
    start = node.start_point.row + 1
    end = max(start, node.end_point.row + int(node.end_point.column > 0))
    return start, end


def parse(lang, text):
    if lang not in CATALOG or lang == "python":
        raise ValueError("Invalid syntax grammar.")
    # This grammar requires complete, fixed-column program units. Its external
    # scanner can stall on a free-standing fragment, even with a parser timeout.
    if (
        lang == "cobol"
        and text.strip()
        and not re.search(r"(?im)^.{6} +(?:IDENTIFICATION|ID)\s+DIVISION\s*\.", text)
    ):
        raise ValueError(
            "Open a full fixed-format COBOL program including its identification division."
        )
    parser = get_parser(lang)
    root = parser.parse(text.encode("utf-8")).root_node
    if root.descendant_count > 800_000:
        raise ValueError("File exceeds the syntax tree budget.")
    stack = [(root, 0)]
    error = None
    while stack:
        node, depth = stack.pop()
        if depth > 155:
            raise ValueError("Expression nesting exceeds the analysis limit.")
        if (node.is_error or node.is_missing) and error is None:
            error = node.start_point.row + 1
        # Missing punctuation can be an unnamed child.
        children = node.children if node.has_error else node.named_children
        stack.extend((n, depth + 1) for n in reversed(children))
    return root, error


def declared_name(node):
    direct = field(node, "name")
    if direct:
        return read(direct)
    decl = field(node, "declarator")
    while decl:
        if decl.type == "qualified_identifier":
            return read(decl)
        if decl.type in IDS or decl.type in ("destructor_name", "operator_name"):
            return read(decl)
        decl = field(decl, "declarator") or child(decl, "function_declarator", "pointer_declarator")
    return read(child(node, *IDS))


def structure(n, lang):
    """Return only names that correspond to real markup or configuration elements."""
    t = n.type
    if lang in MARKUP and t in {
        "element",
        "script_element",
        "style_element",
        "template_element",
        "self_closing_tag",
    }:
        if t == "self_closing_tag" and n.parent.type == "element":
            return
        head = child(n, "start_tag", "self_closing_tag", "STag", "EmptyElemTag") or n
        tag = read(child(head, "tag_name", "Name"))
        if tag:
            return "section", "<" + tag + ">"
    if lang == "markdown" and t == "section":
        h = child(n, "atx_heading", "setext_heading")
        return "section", read(field(h, "heading_content") or h)
    if lang in ("json", "yaml", "toml", "jsonnet") and t in (
        "pair",
        "block_mapping_pair",
        "flow_pair",
        "table",
        "table_array_element",
    ):
        key = field(n, "key") or child(n, "bare_key", "quoted_key", "dotted_key")
        return "section", read(key).strip('"')
    if lang in ("css", "scss") and t in ("rule_set", "keyframes_statement"):
        return "section", read(child(n, "selectors", "keyframes_name"))
    if lang == "sql" and t in (
        "create_table",
        "create_function",
        "create_view",
        "create_schema",
        "create_index",
    ):
        return "section", read(child(n, "object_reference", "identifier"))
    if lang == "graphql" and t in (
        "object_type_definition",
        "operation_definition",
        "interface_type_definition",
        "fragment_definition",
    ):
        return "section", read(child(n, "name"))
    if lang == "dockerfile" and t.endswith("_instruction"):
        return "section", t[:-12].upper()
    if lang in ("terraform", "hcl") and t == "block":
        return "section", " ".join(
            read(x) for x in n.named_children if x.type in ("identifier", "string_lit")
        )
    if lang == "ini" and t == "section":
        return "section", read(child(n, "section_name"))
    if lang == "make" and t == "rule":
        return "section", read(child(n, "targets"))
    if lang == "proto" and t in ("message", "service", "enum"):
        return "type", read(child(n, "message_name", "service_name", "enum_name"))
    if lang == "prisma" and t in ("model_declaration", "model_block", "enum_block"):
        return "type", declared_name(n)


def declaration(n, lang):
    t = n.type
    if n.is_error or n.is_missing:
        return
    if lang in JS and t in ("arrow_function", "function_expression", "generator_function", "class"):
        p = n.parent
        name = None
        if p.type in (
            "variable_declarator",
            "pair",
            "field_definition",
            "public_field_definition",
            "assignment_expression",
        ):
            name = field(p, "name", "key", "property", "left")
        if not name and p.type == "export_statement":
            name = field(n, "name")
            if not name:
                return "function" if t != "class" else "class", "default"
        if not name:
            return
        return ("class" if t == "class" else "function"), read(name)
    if lang == "r" and t == "function_definition":
        return "function", read(field(n.parent, "lhs") if field(n.parent, "rhs") == n else None)
    if lang == "rust" and t == "impl_item":
        return "type", "impl " + read(field(n, "type"))
    if lang == "go" and t == "type_spec":
        return ("class" if child(n, "struct_type") else "type"), declared_name(n)
    if lang == "ruby" and t in ("class", "module", "method"):
        return ("class" if t != "method" else "function"), declared_name(n)
    if lang == "dart" and t == "function_signature":
        return "function", declared_name(n)
    if lang == "julia" and t == "function_definition":
        return "function", declared_name(child(child(n, "signature"), "call_expression") or n)
    if lang == "zig" and t == "Decl":
        return "function", read(field(child(n, "FnProto"), "function"))
    if lang == "elixir" and t == "call":
        prefix = read(field(n, "target"))
        first = child(n, "arguments")
        if prefix in ("defmodule", "defprotocol"):
            return "class", read(child(first, "alias"))
        if prefix in ("def", "defp", "defmacro", "defmacrop"):
            return "function", read(
                field(child(first, "call"), "target") or child(first, "identifier")
            )
    if lang == "ocaml" and t == "let_binding" and child(n, "parameter"):
        return "function", read(field(n, "pattern"))
    if lang in ("elm", "fsharp") and t in ("value_declaration", "function_or_value_defn"):
        left = child(n, "function_declaration_left")
        if left:
            return "function", declared_name(left)
    if lang == "erlang" and t == "fun_decl":
        return "function", read(field(child(n, "function_clause"), "name"))
    if lang == "fortran" and t in ("function", "subroutine"):
        return "function", read(field(child(n, t + "_statement"), "name"))
    if lang in ("haskell", "gleam", "purescript", "agda") and t == "function":
        return "function", declared_name(n)
    if lang == "ada" and t == "subprogram_body":
        return "function", read(
            field(child(n, "procedure_specification", "function_specification"), "name")
        )
    if lang == "pascal" and t == "defProc":
        return "function", read(field(field(n, "header"), "name"))
    if lang == "tcl" and t == "procedure":
        return "function", declared_name(n)
    if lang == "cmake" and t == "function_def":
        return "function", read(
            child(child(child(n, "function_command"), "argument_list"), "argument")
        )
    if lang == "clojure" and t == "list_lit":
        names = n.named_children
        if len(names) > 1 and read(names[0]) in ("defn", "defn-", "defmacro"):
            return "function", read(names[1])
    if lang in ("racket", "scheme") and t == "list":
        parts = n.named_children
        if len(parts) > 1 and read(parts[0]) == "define" and parts[1].type == "list":
            return "function", read(child(parts[1], "symbol"))
    if lang == "commonlisp" and t == "defun":
        return "function", read(field(child(n, "defun_header"), "function_name"))
    if t in FUNCTIONS:
        return "function", declared_name(n)
    if t in METHODS:
        return "method", declared_name(n)
    if t in CLASSES:
        return "class", declared_name(n)
    if t in TYPES:
        if t.endswith("_specifier") and not field(n, "body"):
            return
        return "type", declared_name(n)
    return structure(n, lang)


def index(root, path, lang):
    result = []

    def visit(node, parent=None):
        if node.is_error:
            return
        found = declaration(node, lang)
        if found and found[1]:
            kind, label = found
            if kind == "function" and parent and parent["kind"] in ("class", "type"):
                kind = "method"
            line, end = lines(node)
            if lang == "dart" and node.type == "function_signature":
                after = (
                    node.parent if node.parent.type == "method_signature" else node
                ).next_named_sibling
                if after and after.type == "function_body":
                    end = lines(after)[1]
            data = {
                "id": f"decl:{path}:{node.start_byte}:{node.type}",
                "kind": kind,
                "file": path,
                "label": label,
                "line": line,
                "end": end,
            }
            if parent:
                data["parent"] = parent["id"]
            result.append((node, data))
            parent = data
        for part in node.named_children:
            visit(part, parent)

    visit(root)
    # A Go method's receiver, unlike a Java method's class, is outside its
    # declaration. Associate it only with a unique explicit type in this file.
    if lang == "go":
        classes = defaultdict(list)
        for node, data in result:
            if node.type == "type_spec":
                classes[data["label"]].append(data["id"])
        for node, data in result:
            if node.type != "method_declaration":
                continue
            r = child(field(node, "receiver"), "parameter_declaration")
            typename = read(field(r, "type")).lstrip("*").split("[")[0]
            if len(classes[typename]) == 1:
                data["parent"] = classes[typename][0]
    return result


def analyze(roots, langs, sources):
    from .polyrefs import link

    files = {}
    symbols = {}
    for path, root in roots.items():
        files[path] = {
            "id": "file:" + path,
            "kind": "file",
            "file": path,
            "label": PurePosixPath(path).name,
            "line": 1,
            "end": max(1, len(sources[path].splitlines())),
        }
        symbols[path] = index(root, path, langs[path])
    imports, calls = link(roots, langs, files, symbols)
    active = {e["source"] for e in calls} | {e["target"] for e in calls}
    arch = []
    for path, entries in symbols.items():
        file = files[path]
        if not entries or file["id"] in active or file.get("references"):
            arch.append(dict(file, kind="module"))
        for _, n in entries:
            if n.get("parent"):
                calls.append(
                    {
                        "source": n["parent"],
                        "target": n["id"],
                        "line": n["line"],
                        "kind": "contains" if n["kind"] == "section" else "defines",
                    }
                )
            arch.append(n)
    return {
        "project": {"nodes": list(files.values()), "edges": imports},
        "architecture": {"nodes": arch, "edges": calls},
    }


def scope_for(root, path, lang, scope):
    if scope == "file:" + path:
        return root
    for node, symbol in index(root, path, lang):
        if symbol["id"] == scope:
            return node
    raise ValueError("The selected scope was not found.")
