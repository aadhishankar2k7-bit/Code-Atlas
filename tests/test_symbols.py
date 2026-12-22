"""Relationship tests use source text only, including deliberate side effects."""

import ast
import unittest
from textwrap import dedent

from atlas.symbols import analyze


def graphs(sources):
    sources = {path: dedent(code).strip() for path, code in sources.items()}
    result = analyze({k: ast.parse(v) for k, v in sources.items()}, sources)
    for graph in result.values():
        ids = {node["id"] for node in graph["nodes"]}
        for edge in graph["edges"]:
            assert {edge["source"], edge["target"]} <= ids
    return result["project"], result["architecture"]


def links(graph, kind):
    return {(edge["source"], edge["target"]) for edge in graph["edges"] if edge["kind"] == kind}


def refs(graph, label):
    node = next(n for n in graph["nodes"] if n["label"] == label)
    return {r["label"]: r["status"] for r in node.get("references", [])}


class SymbolTests(unittest.TestCase):
    def test_aliased_calls_keep_all_lines_and_do_not_execute_code(self):
        project, arch = graphs(
            {
                "lib.py": """
                def f():
                    raise RuntimeError("Do not call me")
                raise AssertionError("Do not import me")
            """,
                "main.py": """
                import lib as api
                from lib import f as run
                api.f()
                run()
            """,
            }
        )
        self.assertEqual(links(project, "imports"), {("file:main.py", "file:lib.py")})
        self.assertEqual(links(arch, "calls"), {("file:main.py", "lib.py:1:f")})
        self.assertEqual(project["edges"][0]["lines"], [1, 2])
        self.assertEqual(arch["edges"][0]["lines"], [3, 4])

    def test_src_layout_relative_imports_and_package_reexports(self):
        project, arch = graphs(
            {
                "src/pkg/__init__.py": "from .core import load",
                "src/pkg/core.py": "def load(): pass",
                "src/pkg/tasks/run.py": """
                from .. import core as api
                from ..core import load
                def run():
                    api.load()
                    load()
            """,
                "main.py": "from pkg import load\nload()",
            }
        )
        self.assertEqual(
            links(project, "imports"),
            {
                ("file:main.py", "file:src/pkg/__init__.py"),
                ("file:src/pkg/__init__.py", "file:src/pkg/core.py"),
                ("file:src/pkg/tasks/run.py", "file:src/pkg/core.py"),
            },
        )
        self.assertEqual(
            links(arch, "calls"),
            {
                ("file:main.py", "src/pkg/core.py:1:load"),
                ("src/pkg/tasks/run.py:3:run", "src/pkg/core.py:1:load"),
            },
        )

    def test_dotted_imports_do_not_guess_by_filename(self):
        project, arch = graphs(
            {
                "main.py": """
                import pkg.one
                import pkg.two
                import one
                pkg.one.go()
                pkg.two.go()
                one.go()
            """,
                "pkg/one.py": "def go(): pass",
                "pkg/two.py": "def go(): pass",
            }
        )
        self.assertEqual(
            links(arch, "calls"),
            {
                ("file:main.py", "pkg/one.py:1:go"),
                ("file:main.py", "pkg/two.py:1:go"),
            },
        )
        self.assertEqual(refs(project, "main.py")["one"], "unresolved")

    def test_ambiguous_module_and_standard_library(self):
        project, arch = graphs(
            {
                "tool.py": "def work(): pass",
                "tool/__init__.py": "def work(): pass",
                "main.py": """
                import tool
                from math import sqrt
                from unknown import f
                def run():
                    tool.work()
                    f()
                    print(sqrt(4))
            """,
            }
        )
        self.assertEqual(links(project, "imports"), set())
        self.assertEqual(links(arch, "calls"), set())
        self.assertEqual(
            refs(project, "main.py"),
            {
                "tool": "ambiguous",
                "math.sqrt": "stdlib",
                "unknown.f": "unresolved",
            },
        )
        self.assertEqual(
            refs(arch, "run"),
            {
                "tool.work": "ambiguous",
                "f": "unresolved",
                "print": "builtin",
                "sqrt": "stdlib",
            },
        )

    def test_instance_methods_class_ownership_and_inheritance(self):
        _, arch = graphs(
            {
                "m.py": """
                class Base: pass
                class Client(Base):
                    def run(self): return self.send()
                    def send(self): pass
                def main():
                    client = Client()
                    client.run()
                def other(client):
                    client.run()
            """,
            }
        )
        self.assertEqual(links(arch, "inherits"), {("m.py:2:Client", "m.py:1:Base")})
        self.assertEqual(
            links(arch, "defines"),
            {
                ("m.py:2:Client", "m.py:3:run"),
                ("m.py:2:Client", "m.py:4:send"),
            },
        )
        self.assertEqual(
            links(arch, "calls"),
            {
                ("m.py:5:main", "m.py:2:Client"),
                ("m.py:5:main", "m.py:3:run"),
                ("m.py:3:run", "m.py:4:send"),
            },
        )
        self.assertEqual(refs(arch, "other"), {"client.run": "dynamic"})

    def test_rebinding_and_local_shadow_do_not_create_false_calls(self):
        _, arch = graphs(
            {
                "m.py": """
                def f(): pass
                def parameter(f): f()
                def local():
                    f()
                    f = 2
                def loop(fns):
                    for f in fns:
                        f()
                def comp(fns): return [f() for f in fns]
                def thunk(): return lambda: f()
                def choose(flag):
                    if flag:
                        def f(): pass
                    else:
                        def f(): pass
                    return f()
            """,
            }
        )
        self.assertEqual(links(arch, "calls"), set())
        self.assertEqual(refs(arch, "parameter"), {"f": "dynamic"})
        self.assertEqual(refs(arch, "choose"), {"f": "ambiguous"})

    def test_recursion_nested_functions_async_and_module_order(self):
        _, arch = graphs(
            {
                "m.py": """
                start()
                async def start():
                    def walk(a): return walk(a - 1) if a else 0
                    return walk(3)
                start()
            """,
            }
        )
        self.assertEqual(links(arch, "defines"), {("m.py:2:start", "m.py:3:walk")})
        self.assertEqual(
            links(arch, "calls"),
            {
                ("file:m.py", "m.py:2:start"),
                ("m.py:2:start", "m.py:3:walk"),
                ("m.py:3:walk", "m.py:3:walk"),
            },
        )
        startup = next(e for e in arch["edges"] if e["source"] == "file:m.py")
        self.assertEqual(startup["lines"], [5])
        self.assertEqual(refs(arch, "m.py"), {"start": "unresolved"})

    def test_reexport_cycle_is_unresolved_not_an_infinite_loop(self):
        _, arch = graphs(
            {
                "a.py": "from b import x\ndef run(): x()",
                "b.py": "from a import x",
            }
        )
        self.assertEqual(links(arch, "calls"), set())
        self.assertEqual(refs(arch, "run"), {"x": "dynamic"})

    def test_aliases_and_root_relative_import_resolve_to_runtime_file(self):
        project, arch = graphs(
            {
                "lib.py": "def api(): return 1",
                "lib.pyi": "def api() -> int: ...",
                "main.py": """
                from . import lib
                def run():
                    alias = lib.api
                    alias()
            """,
            }
        )
        self.assertEqual(links(project, "imports"), {("file:main.py", "file:lib.py")})
        self.assertEqual(links(arch, "calls"), {("main.py:2:run", "lib.py:1:api")})

    def test_replaced_methods_and_custom_constructors_stay_uncertain(self):
        _, arch = graphs(
            {
                "m.py": """
                class A:
                    def act(self): pass
                    def replace(self, fn):
                        self.act = fn
                        self.act()
                class B:
                    def __new__(cls): return A()
                    def act(self): pass
                def run(): B().act()
            """,
            }
        )
        self.assertEqual(
            links(arch, "calls"),
            {
                ("m.py:7:__new__", "m.py:1:A"),
                ("m.py:9:run", "m.py:6:B"),
            },
        )
        self.assertIn("self.act", refs(arch, "replace"))
        self.assertEqual(refs(arch, "run")["B().act"], "dynamic")

    def test_dynamic_imports_and_reflection_are_not_guessed(self):
        project, arch = graphs(
            {
                "pkg/__init__.py": "from . import missing",
                "main.py": """
                from importlib import import_module as load
                def run(obj, key):
                    load(key)
                    __import__(key)
                    getattr(obj, key)()
            """,
            }
        )
        self.assertEqual(links(project, "imports"), set())
        self.assertEqual(links(arch, "calls"), set())
        self.assertEqual(refs(project, "__init__.py"), {".missing": "unresolved"})
        for label in ("load", "__import__", "getattr(obj, key)"):
            self.assertEqual(refs(arch, "run")[label], "dynamic")


if __name__ == "__main__":
    unittest.main()
