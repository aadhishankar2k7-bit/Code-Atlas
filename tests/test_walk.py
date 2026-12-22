"""Walkthrough checks against the same source and Flow IDs the viewer receives."""

import json
import unittest
from unittest.mock import patch

from atlas.engine import detail
from atlas.walk import MAX_ITEMS, MAX_STEPS, walk
from atlas.worker import AnalysisWorker
from launch import example


def trace(source, inputs=None):
    return walk("demo.py", source, "demo.py:1:f", inputs or {})


class WalkthroughTests(unittest.TestCase):
    def assert_path(self, path, source, scope, result):
        graph = detail("flow", path, source, scope)
        nodes = {n["id"]: n for n in graph["nodes"]}
        edges = {(e["source"], e["target"]) for e in graph["edges"]}
        steps = result["steps"]
        for i, step in enumerate(steps):
            self.assertEqual(step["line"], nodes[step["id"]]["line"])
            if i:
                self.assertIn((steps[i - 1]["id"], step["id"]), edges)
        self.assertEqual(nodes[steps[0]["id"]]["kind"], "entry")
        self.assertEqual(nodes[steps[-1]["id"]]["kind"], "exit")
        json.dumps(result, allow_nan=False)

    def test_storefront_demo_and_early_return(self):
        data = example()
        source = data["sources"]
        path = "checkout.py"
        scope = next(
            n["id"] for n in data["architecture"]["nodes"] if n["label"] == "process_order"
        )
        goods = [{"qty": 2, "stock": 8, "price": 250}, {"qty": 10, "stock": 12, "price": 100}]
        for items, expected in (
            (goods, {"items": 12, "total": "$14.00"}),
            ([], {"items": 0, "total": "$0.00"}),
            ([{"qty": 1, "stock": 0}], None),
        ):
            with self.subTest(items=items):
                result = walk(path, source[path], scope, {"items": items}, source)
                self.assertEqual(result["status"], "complete", result)
                self.assertEqual(result["result"], expected)
                self.assert_path(path, source[path], scope, result)
                if items == goods:
                    self.assertEqual(
                        [
                            s["values"]["total"]
                            for s in result["steps"]
                            if s["message"] == "Set total"
                        ],
                        [0, 500, 1400],
                    )

    def test_inputs_required_and_default_parameters(self):
        code = "def f(a, b=2, /, *, c=3): return a + b + c"
        info = walk("demo.py", code, "demo.py:1:f", None)
        self.assertEqual(info["status"], "inputs")
        self.assertEqual(info["required"], ["a"])
        self.assertEqual(info["defaults"], {"b": 2, "c": 3})
        self.assertEqual(info["steps"], [])
        self.assertEqual(trace(code, {"a": 5})["result"], 10)
        for inputs in ({"a": 1, "bad": True}, {}):
            self.assertEqual(trace(code, inputs)["status"], "inputs")

    def test_real_back_edges_and_distinct_steps_on_one_line(self):
        code = """def f(n):
    x=0; y=[]
    for i in range(n):
        if i==2: continue
        if i==5: break
        x+=i; y.append(x)
    else:
        y.append(99)
    while x>3:
        x-=1
    return [x,y]
"""
        for n, expected in ((10, [3, [0, 1, 4, 8]]), (0, [0, [99]]), (2, [1, [0, 1, 99]])):
            result = trace(code, {"n": n})
            self.assertEqual(result["status"], "complete")
            self.assertEqual(result["result"], expected)
            self.assert_path("demo.py", code, "demo.py:1:f", result)
            self.assertNotEqual(result["steps"][1]["id"], result["steps"][2]["id"])
            self.assertEqual(result["steps"][2]["values"]["y"], [])

    def test_short_circuit_comprehension_and_snapshot(self):
        code = """def f(rows):
    vals = [row.get("weight",0) for row in rows if row.get("ok")]
    if vals and max(vals)>2:
        vals.append(10)
    return sum(vals)
"""
        inputs = {"rows": [{"ok": True, "weight": 3}, {"ok": False, "weight": 30}, {"ok": True}]}
        res = trace(code, inputs)
        self.assertEqual(res["result"], 13)
        self.assertEqual(res["steps"][1]["values"]["vals"], [3, 0])
        self.assertEqual(trace(code, {"rows": []})["result"], 0)

    def test_no_user_file_access_or_arbitrary_calls(self):
        for tail in (
            "open('demo.txt','w')",
            "__import__('os')",
            "eval('10+2')",
            "locked()",
            "print('hello')",
        ):
            with (
                self.subTest(call=tail),
                patch("builtins.open", side_effect=AssertionError("file access")),
                patch("builtins.print", side_effect=AssertionError("print called")),
            ):
                res = trace("def f():\n    count = 4\n    " + tail + "\n")
                self.assertEqual(res["status"], "stopped")
                self.assertEqual(res["steps"][-1]["line"], 3)
                self.assertEqual(res["steps"][-1]["values"], {"count": 4})
                self.assertNotIn("result", res)

    def test_unknowns_errors_and_resource_bounds_stop(self):
        examples = [
            "return unknown",
            "return (1/0)",
            "return 'a'*100000",
            "return 2**100000",
            "return f()",
            "return 1e1000",
            "while True: pass",
            "for i in range(999999): pass",
            "return (10).__class__",
            "return f'{5:9999999d}'",
            "return [1,2]['hello']",
            "return lambda: 42",
        ]
        for expr in examples:
            with self.subTest(expr=expr):
                res = trace("def f():\n    " + expr)
                self.assertEqual(res["status"], "stopped", res)
                self.assertLessEqual(len(res["steps"]), MAX_STEPS)
                self.assertNotIn("result", res)
                self.assertTrue(res["message"])
                json.dumps(res, allow_nan=False)
        for value in (1 << 60, [0] * (MAX_ITEMS + 1), float("inf"), "a" * 4096):
            self.assertEqual(trace("def f(x):return x", {"x": value})["status"], "stopped")

    def test_module_and_unresolved_helpers(self):
        code = "import missing\nx = 2\ny = missing.foo(x)"
        res = walk("demo.py", code, "file:demo.py", {})
        self.assertEqual(res["status"], "stopped")
        self.assertEqual(res["steps"][-1]["line"], 3)
        self.assertEqual(res["steps"][-1]["values"], {"x": 2})

    def test_worker_api(self):
        worker = AnalysisWorker()
        self.addCleanup(worker.close)
        data = {
            "path": "demo.py",
            "scope": "demo.py:1:f",
            "text": "def f(n): return n+1",
            "inputs": {"n": 5},
        }
        res = json.loads(worker.request("walk", json.dumps(data).encode()))
        self.assertEqual(res["result"], 6)
        with self.assertRaises(ValueError):
            worker.request("walk", json.dumps({**data, "scope": "missing"}).encode())
