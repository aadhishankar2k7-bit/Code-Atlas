"""Run the actual bundled grammars against small, independent source files."""

import unittest

from atlas.polydata import DATA_LANGUAGES, build_data
from atlas.polyglot import index, parse

SAMPLES = {
    "ispc": "int f(int a, int b) { int x=a+b; x += a; return x; }",
    "nim": "proc calc(a: int, bs: seq[int]): int =\n  var x = a\n  for t in bs:\n    if t > 0:\n      x += t\n  return x\n",
    "nqc": "int f(int a, int b) { int x=a+b; x += a; return x; }",
    "qmljs": "import QtQuick 2.0\nItem {function calc(a,b){ let x=a+b; x+=a; return x; }}",
    "actionscript": "function calc(a:int, b:int):int {var x:int=a+b; x += a; return x;}",
    "apex": "class X { Integer calc(Integer a, Integer b){ Integer x=a+b; x+=a; return x; }}",
    "arduino": "int f(int a, char *s){ int x = a, y=4; for(int i=0;i<a;i++){ if(i>0) x += i; } return x; }",
    "bash": 'f() { local x=$1; for t in "$@"; do if ((t>0)); then ((x += t)); fi; done; echo "$x"; }',
    "c": "int f(int a, char *s){ int x = a, y=4; for(int i=0;i<a;i++){ if(i>0) x += i; } return x; }",
    "cpp": "int f(int a, const T& bs){ int x = a; for(auto t : bs){ if(t>0) x += t; } return x; }",
    "csharp": "class Q {int F(int a, int[] bs){ var x = a; foreach(var t in bs){ if(t>0) x += t; } x++; return x; }}",
    "cuda": "int f(int a, char *s){ int x = a, y=4; for(int i=0;i<a;i++){ if(i>0) x += i; } return x; }",
    "d": "int calc(int a, int b) {int x = a+b; x += a; return x;}",
    "dart": "int f(int a, List<int> bs) { var x = a; for (final t in bs){ if(t>0) x += t; } return x; }",
    "fortran": "function calc(a,b) result(x)\ninteger :: a,b,x\nx=a+b\nx=x+1\nend function\n",
    "gdscript": "func f(a, bs):\n var x = a\n for t in bs:\n  if t > 0:\n   x += t\n return x\n",
    "gleam": "pub fn calc(a: Int, b: Int) -> Int {let x = a + b\nx+a}",
    "glsl": "int calc(int a, int b) { int x=a+b; x+=a; return x; }",
    "go": "package test\nfunc f(a int, bs []int) int { x := a; for _, t := range bs { if t>0 { x += t } }; x++; return x }",
    "hack": "<?hh\nfunction calc(int $a, int $b): int { $x = $a + $b; $x += $a; return $x; }",
    "hlsl": "int calc(int a, int b) { int x=a+b; x+=a; return x; }",
    "java": "class Q {int f(int a,int[] bs){ int x = a; for(int t : bs){ if(t>0) x += t; } x++; return x; }}",
    "javascript": "function f(a,b=2){ let x = a; for(const t of a){ if(t>0) x += t; } x++; x = b; return x; }",
    "julia": "function f(a, bs)\nx = a\nfor t in bs\nif t>0\nx += t\nend\nend\nreturn x\nend",
    "kotlin": "fun f(a: Int, bs: IntArray): Int { var x = a; for (t in bs) { if (t>0) x += t }; return x }",
    "lua": "function f(a, bs) local x = a; for _, t in ipairs(bs) do if t>0 then x = x + t end end; return x end",
    "luau": "function calc(a:number,b:number):number local x=a+b; x+=a; return x end",
    "matlab": "function x = calc(a, b)\nx = a+b;\nx = x+1;\nend\n",
    "objc": "@implementation Foo\n- (int)add:(int)a with:(int)b { int x=a+b; x+=a; return x; }\n@end",
    "perl": "sub calc { my ($a, $b)=@_; my $x=$a+$b; $x += $a; return $x; }",
    "php": "<?php function f($a, $bs){ $x = $a; foreach($bs as $t){ if($t>0) $x += $t; } $x++; return $x; }",
    "powershell": "function f($a, $bs) { $x = $a; foreach($t in $bs){ if($t -gt 0){ $x += $t } }; return $x }",
    "r": "f <- function(a, bs) { x <- a; for (t in bs) { if (t>0) x <- x + t }; return(x) }",
    "ruby": "def f(a, bs)\n x = a\n for t in bs\n if t>0\n x += t\n end\n end\n return x\nend",
    "rust": "fn f(a:i32, bs:Vec<i32>) -> i32 { let mut x = a; for t in bs { if t>0 { x += t; } } x = x + 2; x }",
    "scala": "def f(a: Int, bs: List[Int]): Int = { var x = a; for (t <- bs) { if (t>0) x += t }; x }",
    "solidity": "contract X { function calc(uint a, uint b) public pure returns(uint){uint x = a+b; x += a; return x;} }",
    "squirrel": "function calc(a, b){ local x = a+b; x+=a; return x; }",
    "starlark": "def calc(a,b):\n x = a+b\n x += a\n return x\n",
    "swift": "func f(_ a: Int, bs: [Int]) -> Int { var x = a; for t in bs { if t>0 { x += t } }; return x }",
    "tsx": "function f(a:number,b:number=2): number { let x:number = a; for(let i=0;i<a;i++){ if(i>0) x += i; } return x; }",
    "typescript": "function f(a:number,b:number=2): number { let x:number = a; for(let i=0;i<a;i++){ if(i>0) x += i; } return x; }",
    "v": "fn calc(a int, b int) int {\n mut x := a+b\n x += a\n return x\n}",
    "zig": "fn f(a: i32, bs: []i32) i32 { var x = a; for (bs) |t| { if (t>0) x += t; } return x; }",
}


def graph(source, lang="javascript", module=False):
    path = "test." + lang
    root, error = parse(lang, source)
    if error:
        raise AssertionError(f"Parse error on line {error} for {lang}")
    scope = (
        root
        if module
        else next(n for n, sym in index(root, path, lang) if sym["kind"] in ("function", "method"))
    )
    return build_data(scope, path, source, lang)


def relations(g):
    labels = {n["id"]: n["label"] for n in g["nodes"]}
    return {(labels[e["source"]], e["kind"], labels[e["target"]]) for e in g["edges"]}


class DataAccessTests(unittest.TestCase):
    def test_every_advertised_grammar(self):
        self.assertEqual(set(SAMPLES), DATA_LANGUAGES)
        for lang, sample in SAMPLES.items():
            with self.subTest(lang=lang):
                g = graph(sample, lang)
                self.assertEqual(g["warnings"], [])
                nodes = {n["id"]: n for n in g["nodes"]}
                self.assertEqual(len(nodes), len(g["nodes"]))
                for n in nodes.values():
                    self.assertTrue(1 <= n["line"] <= n["end"] <= len(sample.splitlines()))
                for e in g["edges"]:
                    self.assertIn(e["source"], nodes)
                    self.assertIn(e["target"], nodes)
                x = "$x" if lang in ("php", "hack", "powershell", "perl") else "x"
                ids = [
                    n["id"] for n in nodes.values() if n["kind"] == "variable" and n["label"] == x
                ]
                self.assertEqual(len(ids), 1)
                written = {e["kind"] for e in g["edges"] if e["target"] == ids[0]}
                self.assertIn("defines", written)
                if lang != "gleam":  # Gleam uses immutable bindings.
                    self.assertIn("modifies", written)
                self.assertTrue(
                    any(e["source"] == ids[0] and e["kind"] == "reads" for e in g["edges"])
                )
                # Function locals must never leak into module analysis.
                self.assertFalse(
                    any(n["label"] == x for n in graph(sample, lang, module=True)["nodes"])
                )

    def test_loop_header_branch_and_compound_assignment(self):
        g = graph(
            """function f(data: number[]) {
            let x = 0;
            for (const v of data) {
                if (v > 0) x += v;
            }
            return x;
        }""",
            "typescript",
        )
        self.assertEqual(
            relations(g),
            {
                ("let x = 0;", "defines", "x"),
                ("data", "reads", "for (const v of data)"),
                ("for (const v of data)", "defines", "v"),
                ("v", "reads", "if (v > 0)"),
                ("v", "reads", "x += v"),
                ("x", "reads", "x += v"),
                ("x += v", "modifies", "x"),
                ("x", "reads", "return x;"),
            },
        )

    def test_shadowing_and_update_direction(self):
        g = graph("""function f(x) {
            const v = 2;
            { let x = v; x++; }
            return x;
        }""")
        nodes = {n["id"]: n for n in g["nodes"]}
        changes = [e for e in g["edges"] if e["kind"] == "modifies"]
        self.assertEqual([nodes[e["target"]]["line"] for e in changes], [3])
        reads = [
            (nodes[e["source"]]["line"], e["line"])
            for e in g["edges"]
            if e["kind"] == "reads" and nodes[e["source"]]["label"] == "x"
        ]
        self.assertCountEqual(reads, [(3, 3), (1, 4)])

    def test_indirect_writes_do_not_rebind_objects(self):
        g = graph(
            "function f(obj, key, input) { obj[key].n += input; obj.prop = 1; return obj.field; }"
        )
        self.assertEqual({e["kind"] for e in g["edges"]}, {"reads"})
        self.assertEqual({r[0] for r in relations(g)}, {"obj", "key", "input"})
        refs = {ref["label"]: ref["status"] for n in g["nodes"] for ref in n.get("references", [])}
        self.assertEqual(refs["obj[key].n"], "dynamic")
        self.assertEqual(refs["obj.prop"], "dynamic")

    def test_unresolved_free_name(self):
        g = graph("function f(input) { const value = input + external; return value; }")
        self.assertEqual(
            [n["label"] for n in g["nodes"] if n["kind"] == "unresolved"], ["external"]
        )
        self.assertIn(("external", "reads", "const value = input + external;"), relations(g))

    def test_indirect_writes_through_pointers(self):
        for lang, source in (
            ("c", "void f(int *p, int x) { *p=x; }"),
            ("rust", "fn f(p: &mut i32, x:i32) { *p=x; }"),
            ("go", "package pkg\nfunc f(p *int, x int) { *p=x }"),
        ):
            with self.subTest(lang=lang):
                g = graph(source, lang)
                self.assertEqual(relations(g), {("p", "reads", "*p=x"), ("x", "reads", "*p=x")})
                self.assertTrue(
                    any(
                        ref["label"] == "*p" and ref["status"] == "dynamic"
                        for n in g["nodes"]
                        for ref in n.get("references", [])
                    )
                )

    def test_arrow_parameters_and_nested_lambda(self):
        g = graph("const f = ({x: y, z}, args) => { const g = q => q + z; return y + z; }")
        self.assertEqual(
            [n["label"] for n in g["nodes"] if n["kind"] == "parameter"], ["y", "z", "args"]
        )
        self.assertFalse(any(n["label"] == "q" for n in g["nodes"]))
        self.assertEqual(
            {dest for _, kind, dest in relations(g) if kind == "reads"}, {"return y + z;"}
        )
        self.assertEqual(relations(graph("const f = n => n*2;")), {("n", "reads", "n*2")})

    def test_case_insensitive_resolution(self):
        g = graph("function f($InputValue) { $x = $inputvalue; $X += 1; return $x }", "powershell")
        self.assertFalse(any(n["kind"] == "unresolved" for n in g["nodes"]))
        self.assertTrue(any(dest == "$x" and kind == "modifies" for _, kind, dest in relations(g)))

    def test_declared_module_and_nested_function(self):
        g = graph("const x = 1; function f() {const y = x;} const z = x;", module=True)
        self.assertEqual(
            relations(g),
            {
                ("const x = 1;", "defines", "x"),
                ("const z = x;", "defines", "z"),
                ("x", "reads", "const z = x;"),
            },
        )

    def test_go_short_declaration_can_reassign_parameter(self):
        g = graph("package test\nfunc f(x int) int { x, y := pair(); return x+y }", "go")
        self.assertIn(("x, y := pair()", "modifies", "x"), relations(g))
        self.assertIn(("x, y := pair()", "defines", "y"), relations(g))

    def test_catch_variable_shadows_parameter(self):
        g = graph("""function f(err) {
            try { run(); }
            catch (err) { show(err); }
            return err;
        }""")
        names = {n["id"]: n for n in g["nodes"]}
        reads = [
            (names[e["source"]]["line"], e["line"]) for e in g["edges"] if e["kind"] == "reads"
        ]
        self.assertCountEqual(reads, [(3, 3), (1, 4)])

    def test_unsupported_grammar_is_explicit(self):
        root, _ = parse("json", '{"key": 1}')
        g = build_data(root, "data.json", '{"key": 1}', "json")
        self.assertEqual(g["nodes"], [])
        self.assertEqual(g["edges"], [])
        self.assertTrue(g["warnings"])
