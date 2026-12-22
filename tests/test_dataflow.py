"""Data arrows reflect lexical accesses, including shadows and uncertain names."""

import ast
import textwrap
import unittest

from atlas.dataflow import build_data


class DataTests(unittest.TestCase):
    def graph(self, code, *, module=False):
        source = textwrap.dedent(code).strip() + "\n"
        tree = ast.parse(source)
        scope = tree if module else tree.body[0]
        graph = build_data(scope, "src/sample.py", source)
        nodes = graph["nodes"]
        by_id = {n["id"]: n for n in nodes}
        self.assertEqual(len(by_id), len(nodes))
        for node in nodes:
            self.assertEqual(node["file"], "src/sample.py")
            self.assertTrue(1 <= node["line"] <= node["end"] <= len(source.splitlines()))
        self.arcs = {
            (by_id[e["source"]]["label"], e["kind"], by_id[e["target"]]["label"])
            for e in graph["edges"]
        }
        self.nodes = {n["label"]: n for n in nodes}
        return graph

    def test_loop_and_augmented_assignment(self):
        self.graph("""
            def total(values):
                count = 0
                for value in values:
                    if value:
                        count += value
                return count
        """)
        self.assertEqual(self.nodes["values"]["kind"], "parameter")
        self.assertEqual(self.nodes["count"]["line"], 2)
        self.assertEqual(self.nodes["value"]["line"], 3)
        self.assertEqual(
            self.arcs,
            {
                ("count = 0", "defines", "count"),
                ("values", "reads", "for value in values"),
                ("for value in values", "defines", "value"),
                ("value", "reads", "if value"),
                ("value", "reads", "count += value"),
                ("count", "reads", "count += value"),
                ("count += value", "modifies", "count"),
                ("count", "reads", "return count"),
            },
        )

    def test_conditional_binding_does_not_guarantee_reassignment(self):
        self.graph("""
            def pick(flag):
                if flag:
                    x = 1
                x = 2
                x = 3
                del x
        """)
        self.assertIn(("x = 2", "writes", "x"), self.arcs)
        self.assertIn(("x = 3", "modifies", "x"), self.arcs)
        self.assertIn(("del x", "deletes", "x"), self.arcs)

    def test_literals_and_conditional_expressions(self):
        self.graph("""
            def choose(flag):
                flag and (x := 1)
                x = 2
                match flag:
                    case [y] | {"item": y}:
                        return y
                return None
        """)
        self.assertNotIn("return None", self.nodes)
        self.assertIn(("x = 2", "writes", "x"), self.arcs)
        self.assertEqual([kind for _, kind, to in self.arcs if to == "y"], ["defines"])

    def test_unresolved_and_dynamic_accesses(self):
        self.graph("""
            def mutate(obj, i, func):
                global state
                state = func(unknown)
                obj.values[i] += state
        """)
        self.assertEqual(self.nodes["state"]["kind"], "unresolved")
        self.assertEqual(self.nodes["unknown"]["kind"], "unresolved")
        self.assertIn(("state = func(unknown)", "writes", "state"), self.arcs)
        store = "obj.values[i] += state"
        for name in ("obj", "i", "state"):
            self.assertIn((name, "reads", store), self.arcs)
            self.assertNotIn((store, "modifies", name), self.arcs)
        self.assertEqual(self.nodes[store]["references"][0]["status"], "dynamic")
        self.assertEqual(self.nodes["state = func(unknown)"]["references"][0]["label"], "func")

    def test_nested_scopes_and_import_bindings(self):
        self.graph(
            """
            from package import setting as config
            import pkg.tools
            def f(x=config):
                inner = 1
            class Box(pkg.Base):
                field = 2
            convert = lambda value=config: hidden(value)
        """,
            module=True,
        )
        binding = "from package import setting as config"
        self.assertIn((binding, "defines", "config"), self.arcs)
        self.assertIn(("import pkg.tools", "defines", "pkg"), self.arcs)
        self.assertIn(("config", "reads", "def f"), self.arcs)
        self.assertIn(("pkg", "reads", "class Box"), self.arcs)
        default = "convert = lambda value=config: hidden(value)"
        self.assertIn(("config", "reads", default), self.arcs)
        for name in ("x", "inner", "field", "value", "hidden"):
            self.assertNotIn(name, self.nodes)

    def test_comprehensions_keep_distinct_shadowing_bindings(self):
        graph = self.graph("""
            def project(x, scale):
                vals = [x * scale for x in x]
                return x, vals
        """)
        bindings = {n["kind"]: n["id"] for n in graph["nodes"] if n["label"] == "x"}
        self.assertEqual(set(bindings), {"variable", "parameter"})
        readers = {
            e["source"]
            for e in graph["edges"]
            if e["kind"] == "reads" and e["target"] == self.nodes["return x, vals"]["id"]
        }
        self.assertIn(bindings["parameter"], readers)
        self.assertNotIn(bindings["variable"], readers)

    def test_module_declarations_are_used_only_for_free_names(self):
        source = textwrap.dedent("""\
            from pricing import total as price
            offset = 1
            discount = 0
            def calculate(items):
                discount: int
                return price(items) + offset - discount
            def wrapper(price):
                def inner():
                    return price
                return inner
        """)
        module = ast.parse(source)
        graph = build_data(module.body[3], "app.py", source, module=module)
        names = {node["label"]: node for node in graph["nodes"]}
        self.assertEqual(names["price"]["detail"], "Module import")
        self.assertEqual(names["price"]["line"], 1)
        self.assertEqual(names["offset"]["line"], 2)
        self.assertEqual(names["discount"]["kind"], "unresolved")
        nested = module.body[4].body[0]
        graph = build_data(nested, "app.py", source, module=module)
        names = {node["label"]: node for node in graph["nodes"]}
        self.assertEqual(names["price"]["kind"], "unresolved")

    def test_aliases_captures_and_walrus(self):
        self.graph("""
            def parse(stream):
                with stream as data:
                    match data:
                        case {"x": item} if (ok := item):
                            return ok
        """)
        for name in ("data", "item", "ok"):
            self.assertEqual(self.nodes[name]["kind"], "variable")
        self.assertIn(("ok", "reads", "return ok"), self.arcs)

    def test_async_function_and_distinct_statements_on_one_line(self):
        self.graph("""
            async def f(π, /, *args, size, **opts):
                α = π; β = α + α
                try:
                    await opts[size](β)
                except ValueError as err:
                    return err
        """)
        for name in ("π", "args", "size", "opts"):
            self.assertEqual(self.nodes[name]["kind"], "parameter")
        self.assertIn(("α", "reads", "β = α + α"), self.arcs)
        self.assertIn(("except ValueError as err", "defines", "err"), self.arcs)
        self.assertIn(("err", "reads", "return err"), self.arcs)
