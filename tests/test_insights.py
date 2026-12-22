"""Exercise review hints through the same static analysis as imported projects."""

import unittest

from atlas.engine import project
from atlas.insights import insights


class InsightTests(unittest.TestCase):
    def analyze(self, sources):
        data = project([{"path": path, "text": text} for path, text in sources.items()])
        self.assertEqual(data["issues"], [])
        files = {n["id"]: n["file"] for n in data["project"]["nodes"]}
        symbols = {n["id"]: n["file"] for n in data["architecture"]["nodes"]}
        for finding in data["health"]:
            index = files if finding["kind"] == "cycle" else symbols
            self.assertEqual(index[finding["id"]], finding["file"])
            self.assertTrue(1 <= finding["line"] <= len(sources[finding["file"]].splitlines()))
        for package in data["dependencies"]:
            for use in package["uses"]:
                self.assertEqual(files[use["id"]], use["file"])
                self.assertTrue(1 <= use["line"] <= len(sources[use["file"]].splitlines()))
        return data

    def test_cycles_report_real_import_paths_once_per_component(self):
        data = self.analyze(
            {
                "a.py": "# first edge on line 2\nimport c",
                "b.py": "import a",
                "c.py": "import b\nimport d",
                "d.py": "import b",
                "outsider.py": "import a",
                "left.js": 'import "./right";',
                "right.ts": 'import "./left";',
            }
        )
        cycles = {h["file"]: h for h in data["health"] if h["kind"] == "cycle"}
        self.assertEqual(set(cycles), {"a.py", "left.js"})
        self.assertEqual(cycles["a.py"]["line"], 2)
        self.assertEqual(cycles["a.py"]["label"], "a.py → c.py → b.py → a.py")
        self.assertIn("4 files", cycles["a.py"]["detail"])
        self.assertEqual(cycles["left.js"]["label"], "left.js → right.ts → left.js")
        self.assertEqual(data["dependencies"], [])

    def test_long_import_chain_and_long_return_path(self):
        files = {f"part{i}.py": f"import part{i + 1}" for i in range(999)}
        files["part999.py"] = "pass"
        self.assertEqual(self.analyze(files)["health"], [])
        files["part999.py"] = "import part0"
        (cycle,) = self.analyze(files)["health"]
        self.assertIn("1000 files", cycle["label"])
        self.assertTrue(cycle["detail"].endswith("part999.py → part0.py"))

    def test_complexity_is_per_function_with_inclusive_threshold(self):
        data = self.analyze(
            {
                "a.py": (
                    "def outer():\n"
                    "    if x: pass\n"
                    "    def inner():\n"
                    "        if a: pass\n"
                    "        if b: pass\n"
                    "        if c: pass\n"
                    "        if d: pass\n"
                    "        while f: break\n"
                    "    return inner\n"
                ),
                "b.js": (
                    "function host(){ if (x) return 1;\n"
                    "const nested = () => { for(const i of items){"
                    "if(a) break; if(b) break; if(c) break; if(d) break; } }; }"
                ),
            }
        )
        self.assertEqual(
            {(h["label"], h["line"]) for h in data["health"] if h["kind"] == "complexity"},
            {("inner · 5 decisions", 3), ("nested · 5 decisions", 2)},
        )

    def test_unused_hints_skip_exports_entry_points_callbacks_and_decorators(self):
        data = self.analyze(
            {
                "lib.py": (
                    "def orphan(): pass\n"
                    "def callback(): pass\n"
                    "register(callback)\n"
                    "def hook(): pass\n"
                    'name = "hook"\n'
                    "@register\n"
                    "def handler(): pass\n"
                    "class Service:\n"
                    "    def method(self): pass\n"
                    "def main(): pass\n"
                    "def test_service(): pass\n"
                ),
                "lib.ts": (
                    "export function api() {}\n"
                    "export const other = () => null;\n"
                    "const lonely = () => false;\n"
                    "const cb = () => false;\n"
                    "wait(cb);"
                ),
            }
        )
        self.assertEqual(
            {h["label"] for h in data["health"] if h["kind"] == "unused"},
            {"orphan", "lonely"},
        )

    def test_local_python_names_and_manifest_evidence(self):
        data = self.analyze(
            {
                "app.py": (
                    "import os, unknown\n"
                    "from requests import get\n"
                    "from requests.api import post\n"
                    "from helpers import run\n"
                    "from helpers.missing import nope\n"
                    "from . import sibling"
                ),
                "src/helpers.py": "def run(): pass",
                "requirements.txt": "requests[security]>=2\nunused_package==1\n",
            }
        )
        deps = {d["name"]: d["uses"] for d in data["dependencies"]}
        self.assertEqual(set(deps), {"os", "unknown", "requests"})
        self.assertIn("standard library", deps["os"][0]["label"])
        self.assertIn("Unresolved", deps["unknown"][0]["label"])
        self.assertEqual([u["line"] for u in deps["requests"]], [2, 3])
        self.assertTrue(all("requirements.txt" in u["label"] for u in deps["requests"]))
        self.assertEqual(insights(data)["dependencies"], data["dependencies"])

    def test_identically_named_packages_are_separate_across_ecosystems(self):
        data = self.analyze(
            {
                "tool.py": "import demo",
                "ui.js": 'import pad from "demo/pad";',
                "mod.ts": 'export { x } from "demo/utils";',
                "cli.lua": 'local lib = require("demo")',
            }
        )
        self.assertEqual(
            {d["name"]: {u["file"] for u in d["uses"]} for d in data["dependencies"]},
            {
                "demo (JS/TS)": {"ui.js", "mod.ts"},
                "demo (Python)": {"tool.py"},
                "demo (Lua)": {"cli.lua"},
            },
        )

    def test_scoped_packages_nearest_manifest_and_dynamic_imports(self):
        data = self.analyze(
            {
                "package.json": '{"dependencies":{"@tools/store":"1.0"}}',
                "ui.ts": 'import {x} from "@tools/store/dist";\nimport fs from "node:fs";',
                "tools/package.json": '{"dependencies":{"other":"1.0"}}',
                "tools/mod.js": 'const load = import("@tools/store");',
            }
        )
        deps = {d["name"]: d["uses"] for d in data["dependencies"]}
        self.assertEqual(set(deps), {"@tools/store", "node:fs"})
        uses = {u["file"]: u["label"] for u in deps["@tools/store"]}
        self.assertIn("Listed in package.json", uses["ui.ts"])
        self.assertIn("Dynamic", uses["tools/mod.js"])
        self.assertIn("Unresolved", uses["tools/mod.js"])
        self.assertIn("built-in", deps["node:fs"][0]["label"])

    def test_no_packages_inferred_from_comments_computed_names_or_shadowed_require(self):
        data = self.analyze(
            {
                "main.js": (
                    'function loader(require) { return require("shadow"); }\n'
                    'import("./missing");\n'
                    'import("https://example.test/mod.js");\n'
                    "import(variable);\n"
                    "import(`pkg/${key}`);\n"
                    '// require("ignored")\n'
                ),
                "main.py": 'message = "import ignored"\n# from fake import bogus\n',
            }
        )
        self.assertEqual(data["dependencies"], [])

    def test_nonlocal_references_in_native_grammars(self):
        data = self.analyze(
            {
                "cmd/main.go": (
                    'package main\nimport "example.com/app/tools"\n'
                    'import "example.com/app/unknown"\nimport "example.com/external"\n'
                ),
                "tools/util.go": "package tools\nfunc Run(){}",
                "go.mod": "module example.com/app\n",
                "main.rs": "mod local;\nuse local::Symbol;\nuse std::cmp::min;\nuse serde::Serialize;",
                "main.c": '#include "helpers.h"\n#include <stdio.h>\n',
                "Tools.java": "import java.util.List;\nclass Tools {}",
            }
        )
        self.assertEqual(
            {d["name"] for d in data["dependencies"]},
            {"example.com/external", "std", "serde", "stdio.h", "java.util.List"},
        )
