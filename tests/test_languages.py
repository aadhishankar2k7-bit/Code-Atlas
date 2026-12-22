"""Integration tests for catalog dispatch, mixed projects and syntax navigation."""

import base64
import json
import unittest
from unittest.mock import patch

import launch
from atlas import polyglot
from atlas.catalog import CATALOG, language_for
from atlas.engine import detail, project
from atlas.worker import AnalysisWorker
from tests.test_polyflow import SAMPLES

COBOL = (
    "       IDENTIFICATION DIVISION.\n"
    "       PROGRAM-ID. HELLO.\n"
    "       PROCEDURE DIVISION.\n"
    "           DISPLAY 'HELLO'.\n"
    "           STOP RUN.\n"
)


def links(graph):
    labels = {node["id"]: node["label"] for node in graph["nodes"]}
    return {
        (labels[edge["source"]], edge["kind"], labels[edge["target"]]) for edge in graph["edges"]
    }


class CatalogTests(unittest.TestCase):
    def test_all_advertised_names_and_suffixes_dispatch(self):
        for key, info in CATALOG.items():
            self.assertTrue(info["patterns"])
            for pattern in info["patterns"]:
                path = pattern[1:] if pattern.startswith("=") else f"sample.{pattern}"
                with self.subTest(path=path):
                    self.assertEqual(language_for("src/" + path), key)

    def test_ambiguous_extensions_and_manual_override(self):
        cases = [
            ("Dockerfile.dev", "", "dockerfile"),
            ("main.C", "", "cpp"),
            ("file.h", "void test(void);", "c"),
            ("file.h", "namespace util {}", "cpp"),
            ("ui.m", "@implementation App", "objc"),
            ("math.m", "function y = f(x)", "matlab"),
            ("main.v", "pub fn add() {}", "v"),
            ("wire.v", "module demo; endmodule", "verilog"),
            ("install.pp", "class install {}", "puppet"),
        ]
        for path, text, expected in cases:
            with self.subTest(path=path):
                self.assertEqual(language_for(path, text), expected)
        result = project([{"path": "paste", "language": "rust", "text": "fn test() {}"}])
        self.assertEqual(result["languages"], {"paste": "rust"})
        self.assertEqual(result["architecture"]["nodes"][0]["label"], "test")

    def test_invalid_keys_never_reach_the_parser_loader(self):
        with patch.object(polyglot, "get_parser") as loader:
            for key in ("../javascript", "os", "subprocess", "unknown"):
                with self.subTest(key=key):
                    with self.assertRaises(ValueError):
                        project([{"path": "safe.js", "text": "", "language": key}])
                    with self.assertRaises(ValueError):
                        detail("syntax", "safe.js", "", "file:safe.js", key)
                    with self.assertRaises(ValueError):
                        polyglot.parse(key, "")
            loader.assert_not_called()

    def test_all_grammars_in_one_offline_project(self):
        # This checks loading and navigation. Some grammar probes are fragments
        # and intentionally produce a partial parse. Use the same timeout
        # boundary as the app so a stalled native scanner cannot hang this test.
        samples = {**SAMPLES, "cobol": COBOL, "python": "demo = 1\n", "json": '{"a": 1}'}
        entries = [
            {"path": "probe." + key, "language": key, "text": samples.get(key, "demo\n")}
            for key in CATALOG
        ]
        worker = AnalysisWorker()
        self.addCleanup(worker.close)
        result = json.loads(worker.request("analyze", json.dumps({"files": entries}).encode()))
        self.assertEqual([i for i in result["issues"] if not i.get("partial")], [])
        self.assertEqual(len(result["project"]["nodes"]), len(entries))
        for entry in entries:
            with self.subTest(key=entry["language"]):
                query = {**entry, "scope": "file:" + entry["path"], "view": "syntax"}
                tree = json.loads(worker.request("detail", json.dumps(query).encode()))
                root = tree["nodes"][0]
                self.assertEqual(root["route"], [])
                self.assertEqual(root["language"], entry["language"])
                self.assertEqual(root["file"], entry["path"])

    def test_fragment_guard_and_partial_parse_do_not_discard_valid_files(self):
        files = [
            {"path": "fragment.cbl", "text": "demo\n"},
            {"path": "broken.ts", "text": "function broken( { }\n"},
            {"path": "ok.py", "text": "value = 42"},
        ]
        with patch.object(polyglot, "get_parser", wraps=polyglot.get_parser) as loader:
            result = project(files)
            loader.assert_called_once_with("typescript")
        issues = {i["file"]: i for i in result["issues"]}
        self.assertIn("fixed-format", issues["fragment.cbl"]["message"])
        self.assertTrue(issues["broken.ts"]["partial"])
        self.assertEqual(
            {node["file"] for node in result["project"]["nodes"]}, {"ok.py", "broken.ts"}
        )

    def test_missing_delimiters_are_partial_even_without_an_error_node(self):
        files = [
            {"path": "broken.json", "text": '{"test":42'},
            {"path": "broken.js", "text": "function x(y {return y;}"},
        ]
        result = project(files)
        self.assertEqual(
            {issue["file"] for issue in result["issues"] if issue.get("partial")},
            {"broken.json", "broken.js"},
        )


class MixedProjectTests(unittest.TestCase):
    def test_demo_links_and_typescript_details(self):
        result = launch.example(mixed=True)
        self.assertEqual(result["issues"], [])
        self.assertEqual(
            links(result["project"]),
            {
                ("cart.ts", "imports", "pricing.ts"),
                ("cart.ts", "imports", "format.js"),
                ("checkout.py", "imports", "tax.py"),
            },
        )
        self.assertEqual(
            links(result["architecture"]),
            {
                ("cartTotal", "calls", "lineTotal"),
                ("cartTotal", "calls", "money"),
                ("summarize", "calls", "cartTotal"),
                ("lineTotal", "calls", "discount"),
                ("amount_due", "calls", "tax_due"),
                ("available", "calls", "valid"),
            },
        )
        cart = next(n for n in result["architecture"]["nodes"] if n["label"] == "cartTotal")
        args = (cart["file"], result["sources"][cart["file"]], cart["id"])
        flow = detail("flow", *args)
        self.assertTrue(
            {"iterate", "back", "done", "true", "false", "continue", "return"}
            <= {edge["kind"] for edge in flow["edges"]}
        )
        data = detail("data", *args)
        self.assertEqual(
            {kind for a, kind, b in links(data) if "total" in (a, b)},
            {"defines", "reads", "modifies"},
        )
        self.assertEqual(detail("syntax", *args)["nodes"][0]["detail"], "function_declaration")

    def test_nested_config_and_markup_only_show_actual_containment(self):
        result = project(
            [
                {"path": "config.json", "text": '{"main": {"value": 1}}'},
                {"path": "config.yml", "text": "cache:\n  ttl: 60\n"},
                {"path": "page.html", "text": "<main><h1>Header</h1></main>"},
            ]
        )
        self.assertEqual(result["project"]["edges"], [])
        self.assertEqual(
            links(result["architecture"]),
            {
                ("main", "contains", "value"),
                ("cache", "contains", "ttl"),
                ("<main>", "contains", "<h1>"),
            },
        )

    def test_highlights_address_normalized_utf8_bytes(self):
        source = '// café 🍏\r\nconst fruit = "りんご";\r\n'
        for encoding in ("utf-16", "utf-8-sig"):
            with self.subTest(encoding=encoding):
                result = project(
                    [{"path": "fruit.js", "bytes": base64.b64encode(source.encode(encoding))}]
                )
                text = result["sources"]["fruit.js"]
                self.assertEqual(text, source.replace("\r\n", "\n"))
                raw = text.encode("utf-8")
                spans = result["highlights"]["fruit.js"]
                self.assertEqual(len(spans) % 3, 0)
                tokens = []
                previous = 0
                for start, end, _ in zip(spans[::3], spans[1::3], spans[2::3]):
                    self.assertLessEqual(previous, start)
                    self.assertLess(start, end)
                    self.assertLessEqual(end, len(raw))
                    tokens.append(raw[start:end].decode("utf-8"))
                    previous = end
                self.assertIn("// café 🍏", tokens)
                self.assertIn('"りんご"', tokens)


class SyntaxNavigationTests(unittest.TestCase):
    def test_python_parameters_remain_reachable(self):
        result = detail(
            "syntax",
            "sample.py",
            "def add(left, right):\n    return left + right",
            "sample.py:1:add",
        )
        self.assertEqual(
            [node["label"] for node in result["nodes"] if node["detail"] == "arg"],
            ["left", "right"],
        )

    def test_pages_and_drilling_keep_identity_in_both_parsers(self):
        for path, template in (("app.js", "const x{} = 1;"), ("app.py", "x{} = 1")):
            with self.subTest(path=path):
                source = "\n".join(template.format(i) for i in range(15))
                args = ("syntax", path, source, "file:" + path)
                first = detail(*args)
                self.assertEqual(first["total"], 15)
                self.assertEqual(len(first["edges"]), 12)
                last = detail(*args, offset=12)
                children = [n for n in last["nodes"] if len(n["route"]) == 1]
                self.assertEqual([n["line"] for n in children], [13, 14, 15])
                self.assertEqual(first["nodes"][0]["id"], last["nodes"][0]["id"])
                branch = detail(*args, route=children[-1]["route"])
                self.assertEqual(branch["nodes"][0], children[-1])
                self.assertGreater(branch["total"], 0)
                self.assertEqual({e["kind"] for e in branch["edges"]}, {"contains"})

    def test_invalid_routes_cannot_jump_outside_a_branch(self):
        args = ("syntax", "data.json", "[1]", "file:data.json")
        for route in ([-1], [True], [2], ["0"], "0", [0] * 161):
            with self.subTest(route=route), self.assertRaises(ValueError):
                detail(*args, route=route)
        with self.assertRaises(ValueError):
            detail(*args, offset=-1)
