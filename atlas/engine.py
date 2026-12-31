"""Language adapters and the in-memory analysis boundary.

The request supplies bytes, never a path for the server to open. File names
are logical identifiers used only for display and import resolution.
"""

import ast
import base64
import io
import tokenize
import warnings
from pathlib import PurePosixPath

from . import polyglot, syntax
from .catalog import CATALOG, language_for
from .dataflow import build_data
from .flow import build_flow
from .symbols import analyze

MAX_FILES = 1000
MAX_FILE_BYTES = 2 * 1024 * 1024
MAX_BYTES = 16 * 1024 * 1024
MAX_AST_NODES = 800_000


class PythonAdapter:
    extensions = (".py", ".pyw", ".pyi")

    @staticmethod
    def decode(raw):
        encoding, _ = tokenize.detect_encoding(io.BytesIO(raw).readline)
        return raw.decode(encoding)

    @staticmethod
    def parse(path, text):
        # The parser builds syntax trees only. No imports, compile-to-bytecode,
        # eval, type hint resolution or introspection of the subject project.
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(text, filename=path)
        stack = [(tree, 1)]
        count = 0
        while stack:
            node, depth = stack.pop()
            if depth > 160:
                raise ValueError("Expression nesting exceeds the analysis limit.")
            count += 1
            stack.extend((child, depth + 1) for child in ast.iter_child_nodes(node))
        return tree, count

    analyze = staticmethod(analyze)

    @staticmethod
    def detail(view, tree, path, text, scope_id, route=None, offset=0):
        scope = tree if scope_id == "file:" + path else None
        if scope is None:
            for node in ast.walk(tree):
                if (
                    isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and scope_id == f"{path}:{node.lineno}:{node.name}"
                ):
                    scope = node
                    break
        if scope is None:
            raise ValueError("This scope was not found. Choose a function or file.")
        if view == "syntax":
            return syntax.build_syntax(scope, path, text, route, offset)
        if view == "data":
            return build_data(scope, path, text, module=tree)
        if view == "flow":
            return build_flow(scope, path, text)
        raise ValueError("Unknown graph view.")


def filename(name):
    if not isinstance(name, str) or len(name) > 2048 or "\x00" in name:
        raise ValueError("Invalid file name.")
    path = PurePosixPath(name.replace("\\", "/"))
    if path.is_absolute() or ".." in path.parts or ":" in name or not path.name:
        raise ValueError("Choose a source file with a relative path.")
    return str(path)


def project(files, language=None, progress=None, *, review_only=False):
    if not isinstance(files, list) or not 0 < len(files) <= MAX_FILES:
        raise ValueError(f"Choose between 1 and {MAX_FILES} source files.")
    trees, sources, issues = {}, {}, []
    roots, languages, highlights = {}, {}, {}
    total_bytes = total_nodes = 0
    seen = set()
    for entry in files:
        path = filename(entry["path"])
        if progress:
            progress(path)
        explicit = entry.get("language") or language
        lang = language_for(path, explicit=explicit)
        if path in seen:
            raise ValueError(f"Duplicate path: {path}")
        seen.add(path)
        raw = (
            base64.b64decode(entry["bytes"], validate=True)
            if "bytes" in entry
            else entry["text"].encode("utf-8")
        )
        total_bytes += len(raw)
        if total_bytes > MAX_BYTES:
            raise ValueError("Source exceeds 16 MiB. Open a smaller folder.")
        try:
            if len(raw) > MAX_FILE_BYTES:
                raise ValueError("Skipped file larger than 2 MiB.")
            if "bytes" not in entry:
                text = entry["text"].removeprefix("\ufeff")
            elif lang == "python":
                text = PythonAdapter.decode(raw)
            elif raw.startswith((b"\xff\xfe", b"\xfe\xff")):
                text = raw.decode("utf-16")
            else:
                text = raw.decode("utf-8-sig")
            if "\x00" in text:
                raise ValueError("Binary input cannot be analyzed.")
            lang = language_for(path, text, explicit)
            languages[path] = lang
            sources[path] = text.replace("\r\n", "\n").replace("\r", "\n")
            if lang == "python":
                tree, count = PythonAdapter.parse(path, sources[path])
                trees[path] = tree
            else:
                root, error = polyglot.parse(lang, sources[path])
                roots[path] = root
                count = root.descendant_count
                highlights[path] = syntax.highlight(root)
                if error:
                    issues.append(
                        {
                            "file": path,
                            "line": error,
                            "partial": True,
                            "message": "Partial parse. Some syntax was not recognized by the "
                            + CATALOG[lang]["name"]
                            + " parser.",
                        }
                    )
        except (SyntaxError, ValueError, LookupError, RecursionError, OverflowError) as exc:
            issues.append(
                {
                    "file": path,
                    "line": getattr(exc, "lineno", None) or 1,
                    "message": getattr(exc, "msg", None) or str(exc),
                }
            )
            continue
        total_nodes += count
        if total_nodes > MAX_AST_NODES:
            raise ValueError("Too many syntax elements. Choose a smaller subfolder.")
    if progress:
        progress(None)
    if review_only:
        from .review import review

        return review(trees, roots, languages)
    graphs = PythonAdapter.analyze(trees, sources)
    if roots:
        more = polyglot.analyze(roots, {path: languages[path] for path in roots}, sources)
        for mode in ("project", "architecture"):
            for key in ("nodes", "edges"):
                graphs[mode][key].extend(more[mode][key])
    for graph in graphs.values():
        for node in graph["nodes"]:
            node["language"] = languages[node["file"]]
    result = {
        **graphs,
        "sources": sources,
        "issues": issues,
        "languages": languages,
        "highlights": highlights,
    }
    from .insights import insights

    result.update(insights(result, trees, roots))
    return result


def detail(view, path, text, scope, language=None, route=None, offset=0):
    path = filename(path)
    language = language_for(path, text, language)
    if len(text.encode("utf-8")) > MAX_FILE_BYTES * 4:
        raise ValueError("Source too large.")
    if language == "python":
        tree, _ = PythonAdapter.parse(path, text)
        result = PythonAdapter.detail(view, tree, path, text, scope, route, offset)
    else:
        from . import polydata, polyflow

        root, _ = polyglot.parse(language, text)
        target = polyglot.scope_for(root, path, language, scope)
        if view == "syntax":
            result = syntax.build_syntax(target, path, text, route, offset)
        elif view == "flow":
            result = polyflow.build_flow(target, path, text, language)
        elif view == "data":
            result = polydata.build_data(target, path, text, language)
        else:
            raise ValueError("Unknown graph view.")
    for node in result["nodes"]:
        node["language"] = language
    return result
