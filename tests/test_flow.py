"""Control-flow paths, including negative checks for invented fallthrough."""

import ast
import textwrap
import unittest

from atlas.flow import build_flow


class FlowTests(unittest.TestCase):
    def graph(self, code, *, module=False):
        source = textwrap.dedent(code).strip() + "\n"
        tree = ast.parse(source)
        scope = tree if module else tree.body[0]
        graph = build_flow(scope, "src/sample.py", source)
        by_id = {node["id"]: node for node in graph["nodes"]}
        self.assertEqual(len(by_id), len(graph["nodes"]))
        for node in graph["nodes"]:
            self.assertEqual(node["file"], "src/sample.py")
            self.assertLessEqual(1, node["line"])
            self.assertLessEqual(node["line"], node["end"])
            self.assertLessEqual(node["end"], len(source.splitlines()))
        self.labels = [node["label"] for node in graph["nodes"]]
        self.arcs = {
            (by_id[edge["source"]]["label"], edge["kind"], by_id[edge["target"]]["label"])
            for edge in graph["edges"]
        }
        return graph

    def test_exhaustive_branches_never_fall_through(self):
        self.graph("""
            def sign(x):
                if x < 0:
                    return -1
                elif x == 0:
                    return 0
                else:
                    return 1
                unreachable()
        """)
        self.assertEqual(
            self.arcs,
            {
                ("sign()", "next", "if x < 0"),
                ("if x < 0", "true", "return -1"),
                ("if x < 0", "false", "elif x == 0"),
                ("elif x == 0", "true", "return 0"),
                ("elif x == 0", "false", "return 1"),
                ("return -1", "return", "Exit"),
                ("return 0", "return", "Exit"),
                ("return 1", "return", "Exit"),
            },
        )
        self.assertNotIn("unreachable()", self.labels)

    def test_for_continue_break_else_back_edge(self):
        self.graph("""
            def total(xs):
                t = 0
                for x in xs:
                    if x == 0:
                        continue
                    if x < 0:
                        break
                    t += x
                else:
                    t += 1
                return t
        """)
        self.assertIn(("for x in xs", "iterate", "if x == 0"), self.arcs)
        self.assertIn(("if x == 0", "false", "if x < 0"), self.arcs)
        self.assertIn(("continue", "continue", "for x in xs"), self.arcs)
        self.assertIn(("for x in xs", "done", "t += 1"), self.arcs)
        self.assertIn(("t += x", "back", "for x in xs"), self.arcs)
        self.assertIn(("break", "break", "return t"), self.arcs)
        self.assertNotIn(("break", "break", "t += 1"), self.arcs)

    def test_while_and_nested_loop_jump_targets(self):
        self.graph("""
            def consume(xs):
                while xs:
                    for x in xs:
                        if x:
                            break
                    else:
                        continue
                    xs.pop()
                return xs
        """)
        self.assertIn(("while xs", "true", "for x in xs"), self.arcs)
        self.assertIn(("while xs", "false", "return xs"), self.arcs)
        self.assertIn(("continue", "continue", "while xs"), self.arcs)
        self.assertIn(("break", "break", "xs.pop()"), self.arcs)
        self.assertIn(("xs.pop()", "back", "while xs"), self.arcs)

    def test_unconditional_loop_and_constant_false(self):
        self.graph("""
            def stay():
                while True:
                    if False:
                        break
                    work()
                return
        """)
        self.assertNotIn("break", self.labels)
        self.assertNotIn("Exit", self.labels)
        self.assertNotIn("return", self.labels)
        self.assertIn(("work()", "back", "while True"), self.arcs)

    def test_literal_iterables_do_not_create_impossible_branches(self):
        self.graph("""
            def first():
                for x in []:
                    never()
                for item in [1, 2]:
                    return item
                else:
                    unreachable()
        """)
        self.assertNotIn("never()", self.labels)
        self.assertNotIn("unreachable()", self.labels)
        self.assertIn(("for x in []", "done", "for item in [1, 2]"), self.arcs)
        self.assertIn(("for item in [1, 2]", "iterate", "return item"), self.arcs)

    def test_match_guard_and_catch_all(self):
        self.graph("""
            def format_number(n):
                match n:
                    case 0:
                        return "zero"
                    case v if v < 0:
                        return "negative"
                    case _:
                        raise ValueError(n)
                never()
        """)
        self.assertIn(("case 0", "false", "case v if v < 0"), self.arcs)
        self.assertIn(("case v if v < 0", "false", "case _"), self.arcs)
        self.assertIn(("case _", "true", "raise ValueError(n)"), self.arcs)
        self.assertIn(("raise ValueError(n)", "raise", "Exception"), self.arcs)
        self.assertNotIn("never()", self.labels)

    def test_try_handlers_and_finally_do_not_swallow_return(self):
        graph = self.graph("""
            def check(ok):
                try:
                    if ok:
                        return True
                    raise ValueError()
                except ValueError:
                    recover()
                finally:
                    cleanup()
                return False
        """)
        self.assertIn(("raise ValueError()", "raise", "except ValueError"), self.arcs)
        self.assertIn(("except ValueError", "true", "recover()"), self.arcs)
        self.assertTrue(graph["warnings"])
        nodes = {n["id"]: n["label"] for n in graph["nodes"]}
        cleanup = next(e["target"] for e in graph["edges"] if nodes[e["source"]] == "return True")
        self.assertEqual(nodes[cleanup], "cleanup()")
        self.assertEqual(
            [nodes[e["target"]] for e in graph["edges"] if e["source"] == cleanup],
            ["Exit"],
        )

    def test_context_manager_suppression_is_dynamic(self):
        graph = self.graph("""
            def commit(tx):
                with tx:
                    raise RuntimeError()
                save()
        """)
        unresolved = [n["label"] for n in graph["nodes"] if n["kind"] == "unresolved"]
        self.assertEqual(unresolved, ["Exception suppressed?"])
        self.assertIn(("Exception suppressed?", "true", "save()"), self.arcs)
        self.assertIn(("Exception suppressed?", "false", "Exception"), self.arcs)

    def test_unicode_multiline_and_nested_scopes(self):
        graph = self.graph("""
            async def collect(items):
                def hidden():
                    return None
                async for café in items:
                    if (café
                        and café.valid):
                        await save(café)
        """)
        self.assertNotIn("return None", self.labels)
        self.assertIn(("if café and café.valid", "true", "await save(café)"), self.arcs)
        self.assertIn(("await save(café)", "back", "async for café in items"), self.arcs)
        test = next(n for n in graph["nodes"] if n["kind"] == "condition")
        self.assertEqual((test["line"], test["end"]), (5, 6))

    def test_module_scope_does_not_expand_function_bodies(self):
        self.graph(
            """
            def call():
                return 'hidden'
            call()
        """,
            module=True,
        )
        self.assertEqual(self.labels, ["Module", "def call", "call()", "Exit"])


if __name__ == "__main__":
    unittest.main()
