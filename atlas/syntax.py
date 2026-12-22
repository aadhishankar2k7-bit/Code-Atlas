"""Small, navigable slices of the actual grammar tree, plus token colors."""

import ast

from .polyglot import lines, read


def _children(node):
    if isinstance(node, ast.AST):
        # Containers such as arguments, withitem and comprehension don't
        # carry a line number. Keep their source-located children reachable.
        children = []
        for child in ast.iter_child_nodes(node):
            if getattr(child, "lineno", None):
                children.append(child)
            else:
                children.extend(_children(child))
        return children
    return node.named_children


def _describe(node, text):
    if isinstance(node, ast.AST):
        name = type(node).__name__
        start = getattr(node, "lineno", 1)
        end = getattr(node, "end_lineno", None) or max(1, text.count("\n") + 1)
        label = (
            getattr(node, "name", None)
            or getattr(node, "id", None)
            or (node.arg if isinstance(node, ast.arg) else name)
        )
    else:
        name = node.type
        start, end = lines(node)
        label = read(node, 72) if not node.named_child_count else ""
        label = label or name.replace("_", " ")
    return name, str(label), start, end


def build_syntax(scope, path, text, route=None, offset=0):
    """Show a branch and its children, and one more level for small branches."""
    route = route or []
    if not isinstance(route, list) or len(route) > 160 or type(offset) is not int or offset < 0:
        raise ValueError("Invalid syntax branch.")
    branch = scope
    for pos in route:
        kids = _children(branch)
        if type(pos) is not int or not 0 <= pos < len(kids):
            raise ValueError("This syntax branch is unavailable.")
        branch = kids[pos]
    nodes, edges = [], []

    def add(node, indices, parent=None):
        name, label, start, end = _describe(node, text)
        key = "syntax:" + path + ":" + ".".join(map(str, indices))
        count = len(_children(node))
        entry = {
            "id": key,
            "kind": "branch" if count else "token",
            "label": label,
            "line": start,
            "end": end,
            "file": path,
            "detail": name,
            "route": indices,
            "children": count,
        }
        if name == "ERROR":
            entry["kind"] = "unresolved"
        nodes.append(entry)
        if parent:
            edges.append({"source": parent, "target": key, "kind": "contains", "line": start})
        return key

    key = add(branch, route)
    children = _children(branch)
    page = children[offset : offset + 12]
    grandchildren = [_children(node) for node in page]
    expand = sum(map(len, grandchildren)) + len(page) <= 10
    for i, node in enumerate(page):
        here = route + [offset + i]
        inner = add(node, here, key)
        if expand:
            for j, part in enumerate(grandchildren[i]):
                add(part, here + [j], inner)
    return {
        "nodes": nodes,
        "edges": edges,
        "route": route,
        "offset": offset,
        "total": len(children),
    }


def highlight(root):
    """Emit ordered UTF-8 offsets for actual tokens. The UI always escapes text."""
    # Integer codes keep the loopback payload small on large imports.
    spans = []
    stack = [root]
    while stack and len(spans) < 80000:
        node = stack.pop()
        if node.end_byte <= node.start_byte:
            continue
        t = node.type.lower()
        style = None
        if "comment" in t:
            style = 1
        elif t in (
            "string",
            "string_literal",
            "quoted_string",
            "raw_string_literal",
            "template_string",
            "char_literal",
            "character",
            "character_literal",
            "string_scalar",
            "string_value",
            "attribute_value",
        ):
            style = 2
        elif t in (
            "integer",
            "float",
            "number",
            "true",
            "false",
            "null",
            "nil",
            "none",
            "boolean",
            "integer_literal",
            "decimal_integer_literal",
            "int_literal",
            "float_literal",
            "number_literal",
        ):
            style = 3
        elif t in (
            "type_identifier",
            "type_name",
            "tag_name",
            "primitive_type",
            "builtin_type",
            "predefined_type",
            "property_name",
            "class_name",
        ):
            style = 4
        elif (
            not node.is_named
            and node.child_count == 0
            and t.replace("_", "").isalpha()
            or t.startswith("keyword_")
            or t == "keyword"
        ):
            style = 5
        elif t in (
            "identifier",
            "name",
            "function_name",
            "field_identifier",
            "simple_identifier",
            "property_identifier",
        ):
            parent = node.parent
            callable_context = parent and any(
                part in parent.type for part in ("function", "method", "call", "invocation")
            )
            if callable_context and (
                parent.child_by_field_name("name") == node
                or parent.child_by_field_name("function") == node
                or parent.child_by_field_name("declarator") == node
                or t == "function_name"
            ):
                style = 6
        if style:
            spans.extend((node.start_byte, node.end_byte, style))
        else:
            stack.extend(reversed(node.children))
    return spans
