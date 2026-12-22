"""Cross-file graph checks run through the actual Tree-sitter adapters."""

import unittest

from atlas.engine import project


def inspect(sources):
    data = project([{"path": p, "text": s} for p, s in sources.items()])
    labels = {}
    edges = set()
    references = set()
    for mode in ("project", "architecture"):
        graph = data[mode]
        labels = {n["id"]: n["label"] for n in graph["nodes"]}
        assert len(labels) == len(graph["nodes"])
        for n in graph["nodes"]:
            for r in n.get("references", []):
                references.add((n["label"], r["label"], r["status"]))
        for e in graph["edges"]:
            edges.add((labels[e["source"]], e["kind"], labels[e["target"]]))
    return edges, references


class PolyRefsTests(unittest.TestCase):
    def test_nested_javascript_write_invalidates_outer_binding(self):
        edges, refs = inspect(
            {
                "main.ts": """
            function go() {}
            function helper() {}
            function swap(fn) {go=fn;}
            function local(helper, fn) {helper=fn;}
            function run(fn){swap(fn);go();helper();}
            class A { first(){this.second()} second(){} }
            A.prototype.second=other;
            """
            }
        )
        self.assertIn(("run", "calls", "helper"), edges)
        self.assertNotIn(("run", "calls", "go"), edges)
        self.assertIn(("run", "go", "dynamic"), refs)
        self.assertNotIn(("first", "calls", "second"), edges)
        self.assertIn(("first", "this.second", "dynamic"), refs)

    def test_namespace_boundaries_and_receiver_requirements(self):
        for path, code in {
            "app.rs": "use external::go; mod nested { pub fn go() {} } fn run(){go()}",
            "lib.rs": "fn go() {} mod nested { use external::go; pub fn run(){go()} }",
            "app.php": "<?php namespace A; function go(){} namespace B; function run(){go();}",
            "app.kt": "fun String.go()=1\nfun run()=go()",
        }.items():
            with self.subTest(path=path):
                edges, refs = inspect({path: code})
                self.assertNotIn(("run", "calls", "go"), edges)
                self.assertTrue(any(r[:2] == ("run", "go") for r in refs))

    def test_named_and_default_js_imports_and_aliases(self):
        edges, refs = inspect(
            {
                "src/main.ts": """
            import normalize, {plus as sum} from '../math/lib.js';
            import * as math from '../math/lib.js';
            export const run = () => normalize(sum(1,2) + math.plus(2,3));
            function bad() {math.hidden();}
            """,
                "math/lib.js": """
            export default function clean(x) {return x;}
            const add = (a,b) => a + b;
            export {add as plus};
            function hidden() {}
            """,
                "other/lib.js": "export function plus() {}",
            }
        )
        self.assertSetEqual(
            edges,
            {
                ("main.ts", "imports", "lib.js"),
                ("run", "calls", "clean"),
                ("run", "calls", "add"),
            },
        )
        self.assertIn(("bad", "math.hidden", "unresolved"), refs)

    def test_js_shadowed_functions_and_receivers(self):
        edges, refs = inspect(
            {
                "a.js": """
            function go() {}
            function param(go){go();}
            function user(obj){obj.go();}
            function changed(){let go = choice();go();}
            function embedded(){arr.map(x=>go(x));}
            class Base {}
            class Child extends Base {
              one(){this.two();}
              two(){}
              static three(){}
            }
            Child.two();
            Child.three();
        """
            }
        )
        self.assertIn(("one", "calls", "two"), edges)
        self.assertIn(("Child", "inherits", "Base"), edges)
        self.assertIn(("a.js", "calls", "three"), edges)
        self.assertNotIn(("a.js", "calls", "two"), edges)
        self.assertFalse(any(e[1:] == ("calls", "go") for e in edges))
        self.assertIn(("param", "go", "dynamic"), refs)
        self.assertIn(("user", "obj.go", "dynamic"), refs)

    def test_commonjs_and_ambiguous_modules(self):
        edges, refs = inspect(
            {
                "main.cjs": """
            const {inc:plus} = require('./math');
            const lib = require('./math');
            const bad = require('./dup');
            function run(x) {return plus(x) + lib.inc(x) + bad.inc(x);}
            """,
                "math/index.js": "function add(x){return x+1;} module.exports={inc:add};",
                "dup.ts": "export function inc(){}",
                "dup.js": "export function inc(){}",
            }
        )
        self.assertEqual(edges, {("main.cjs", "imports", "index.js"), ("run", "calls", "add")})
        self.assertTrue(any(label == "bad.inc" for _, label, _ in refs))

    def test_shadows_in_other_grammars(self):
        for path, code in {
            "a.c": "void go(void){} void run(void (*fn)(void)){void (*go)(void)=fn;go();}",
            "a.dart": "void go() {} void run(int x, void Function() go) {go();}",
            "a.lua": "local function go() end\nlocal function run(x, go) go() end",
            "a.jl": "function go()\n1\nend\nfunction run(go)\ngo()\nend",
            "a.zig": "fn go() void {} fn run(go: fn () void) void { go(); }",
            "a.gd": "func go():\n    return 1\nfunc run(go):\n    return go()\n",
            "a.js": "function go() {} const run = function go(){go()};",
        }.items():
            with self.subTest(path=path):
                edges, refs = inspect({path: code})
                self.assertNotIn(("run", "calls", "go"), edges)
                self.assertIn(("run", "go", "dynamic"), refs)

    def test_constructor_and_receiver_syntax(self):
        edges, refs = inspect(
            {
                "a.js": "class Demo {} function make(){return new Demo()} function bad(){Demo()}",
                "B.java": "class B { void go() {} void run(B self){ self.go(); } }",
            }
        )
        self.assertIn(("make", "calls", "Demo"), edges)
        self.assertNotIn(("bad", "calls", "Demo"), edges)
        self.assertNotIn(("run", "calls", "go"), edges)
        self.assertIn(("run", "self.go", "dynamic"), refs)

    def test_unrelated_files_never_bind_by_short_name(self):
        edges, refs = inspect(
            {
                "js/app.js": "function run(){ work(); import(name); }",
                "js/lib.js": "function work(){}",
                "lib.rs": "fn work(){}",
                "lib.py": "def work():pass",
            }
        )
        self.assertEqual(edges, set())
        self.assertIn(("run", "work", "unresolved"), refs)
        self.assertIn(("run", "import(name)", "dynamic"), refs)

    def test_java_and_kotlin_packages(self):
        edges, _ = inspect(
            {
                "src/app/App.java": "package app; import foo.Util; class App { int f(){return Util.sum(1);} }",
                "src/foo/Util.java": "package foo; public class Util { public static int sum(int i){return i+1;} }",
                "src/ui.kt": "package app\nimport lib.add as plus\nfun inc(x:Int):Int = plus(x)",
                "src/lib.kt": "package lib\nfun add(x:Int):Int = x+1",
            }
        )
        self.assertIn(("App.java", "imports", "Util.java"), edges)
        self.assertIn(("f", "calls", "sum"), edges)
        self.assertIn(("ui.kt", "imports", "lib.kt"), edges)
        self.assertIn(("inc", "calls", "add"), edges)

    def test_overloaded_method_is_ambiguous(self):
        edges, refs = inspect(
            {
                "Demo.java": """
        class Demo {
            void go(){f(42);}
            int f(int arg){return arg;}
            String f(String arg){return arg;}
        }
        """
            }
        )
        self.assertNotIn(("go", "calls", "f"), edges)
        self.assertIn(("go", "f", "ambiguous"), refs)

    def test_go_module_rust_and_dart(self):
        edges, _ = inspect(
            {
                "server/go.mod": "module example.org/demo\n",
                "server/main.go": 'package main\nimport lib "example.org/demo/util"\nfunc main(){lib.Add();work()}',
                "server/util/math.go": "package util\nfunc Add() {}",
                "server/extra.go": "package main\nfunc work(){}",
                "main.rs": "use crate::util::inc as add; mod util; fn run(){add(2);util::inc(3);}",
                "util.rs": "pub fn inc(x:i32) -> i32 {x+1}",
                "lib.dart": "int more(int x) => x+1;",
                "app.dart": "import 'lib.dart' as m; void start(){m.more(1);}",
            }
        )
        self.assertEqual(
            edges,
            {
                ("main.go", "imports", "math.go"),
                ("main", "calls", "Add"),
                ("main", "calls", "work"),
                ("main.rs", "imports", "util.rs"),
                ("run", "calls", "inc"),
                ("app.dart", "imports", "lib.dart"),
                ("start", "calls", "more"),
            },
        )

    def test_source_relative_dependencies(self):
        edges, _ = inspect(
            {
                "script.php": "<?php require_once __DIR__ . '/boot.php';",
                "boot.php": "<?php echo 'hi';",
                "app.rb": "require_relative 'lib/work'",
                "lib/work.rb": "def run;end",
                "src/x.cpp": '#include "../headers/a.h"\nint main(){ return 2; }',
                "headers/a.h": "int add(int a,int b);",
                "index.html": '<script src="main.js"></script><link href="site.css"/>',
                "main.js": "function hello(){}",
                "site.css": '@import url("./base.css");',
                "base.css": "body { color: gray; }",
            }
        )
        self.assertTrue(
            {
                ("script.php", "imports", "boot.php"),
                ("app.rb", "imports", "work.rb"),
                ("x.cpp", "imports", "a.h"),
                ("index.html", "imports", "main.js"),
                ("index.html", "imports", "site.css"),
                ("site.css", "imports", "base.css"),
            }
            <= edges
        )

    def test_calls_in_other_language_families(self):
        for path, code in {
            "test.c": "int inc(int x){return x+1;} int go(){return inc(1);}",
            "test.cpp": "int inc(int x){return x+1;} int go(){return inc(1);}",
            "test.cs": "class Calc { static int inc(int x){return x+1;} static int go(){return inc(1);} }",
            "test.lua": "local function inc(x) return x+1 end\nlocal function go() local v = inc(1); return v end",
            "test.rb": "def inc(x);x+1;end\ndef go; inc(2); end",
            "test.php": "<?php function inc($x) {return $x+1;} function go() {return inc(2);}",
            "test.swift": "func inc(_ x:Int) -> Int {return x+1}\nfunc go() -> Int {return inc(2)}",
            "test.r": "inc <- function(x) x+1\ngo <- function() inc(1)",
            "test.sh": 'inc() { echo "$1"; }\ngo() { inc 1; }',
            "test.zig": "fn inc() void {} fn go() void {inc();}",
            "test.gd": "func inc(x):\n    return x+1\nfunc go():\n    return inc(2)\n",
            "test.sol": "contract Math { function inc() public {} function go() public {inc();} }",
            "test.scala": "object Math { def inc(x:Int) = x+1; def go() = inc(2) }",
        }.items():
            with self.subTest(path=path):
                edges, _ = inspect({path: code})
                self.assertIn(("go", "calls", "inc"), edges)
