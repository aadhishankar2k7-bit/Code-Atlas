"""Trace real grammar nodes through the same scope index used by the app."""

import unittest

from atlas import polyglot
from atlas.polyflow import FLOW_LANGUAGES, build_flow

# A collection iteration or counted loop, an inner branch and a normal
# return in every grammar advertised as supporting statement-level Flow.
SAMPLES = {
    "actionscript": "function f(n:int):int {for(var i:int=0;i<n;i++){if(i<1)continue;}return 0;}",
    "ada": "function F(X : Integer) return Integer is\nbegin\n for I in 1..X loop\n  if I < 2 then\n   exit;\n  end if;\n end loop;\n return 0;\nend F;",
    "apex": "class C { Integer f(List<Integer> xs){for(Integer x:xs){if(x<0) continue;}return 1;} }",
    "bash": 'f(){ for x in "$@"; do if [[ $x -lt 0 ]]; then continue; fi; done; return 0; }',
    "csharp": "class C { int F(int[] xs) { foreach(int x in xs){if(x<0) continue;} return 0;} }",
    "dart": "int f(List<int> xs) {for (int x in xs) {if(x<0) continue;} return 0;}",
    "fortran": "integer function f(x)\n integer :: x,i\n f=0\n do i=1,x\n if (i<1) then\n cycle\n end if\n end do\n return\nend function f",
    "gdscript": "func f(xs):\n for x in xs:\n  if x < 0:\n   continue\n return 0\n",
    "go": "package main\nfunc f(xs []int) int {for _,x := range xs {if x<0{continue}};return 0}",
    "hack": "<?hh\nfunction f(vec<int> $xs): int {foreach ($xs as $x){if ($x<0) continue;}return 0;}",
    "java": "class C { int f(int[] xs) { for(int x : xs){if(x<0) continue;} return 0;} }",
    "javascript": "function f(xs){for(const x of xs){if (x<0) continue;} return 0;}",
    "julia": "function f(xs)\n for x in xs\n if x < 0\n continue\n end\n end\n return 0\nend",
    "kotlin": "fun f(xs: List<Int>): Int {\n for(x in xs) { if (x < 0) continue }\n return 0\n}",
    "lua": "function f(xs) for _,x in ipairs(xs) do if x<0 then break end end return 0 end",
    "luau": "function f(xs: {number}) for _,x in ipairs(xs) do if x<0 then continue end end return 0 end",
    "matlab": "function y=f(x)\n y=0;\n for i=1:x\n if i<0\n continue\n end\n end\n return\nend",
    "nim": "proc f(x:int): int =\n  for i in 1..x:\n    if i < 0:\n      continue\n  return 0\n",
    "pascal": "program Main;\nfunction f(x:integer):integer;\nbegin\nwhile x>0 do begin\nif x<2 then break;\nx:=x-1;\nend;\nexit(x)\nend;\nbegin end.",
    "perl": "sub f { foreach my $x (@_) { if ($x<0) { next; } } return 0; }",
    "php": "<?php function f($xs) { foreach ($xs as $x) { if($x<0) continue; } return 0; }",
    "powershell": "function f($xs) { foreach ($x in $xs) { if($x -lt 0){ continue } }; return 0 }",
    "qmljs": "import QtQuick 2.15\nItem { function f(xs){for(const x of xs){if(x<0)continue;}return xs;} }",
    "r": "f <- function(xs){for (x in xs){if (x<0) next}; return(0)}",
    "ruby": "def f(xs)\n for x in xs\n if x<0\n next\n end\n end\n return 0\nend",
    "rust": "fn f(xs: &[i64])->i64 {for x in xs {if *x < 0 { continue; }} return 0;}",
    "scala": "def f(xs: List[Int]): Int = {for (x <- xs) { if (x>=0) println(x) }; return 0}",
    "solidity": "contract C { function f(int x) external returns (int){ for(int i=0;i<x;i++){if(i==1)continue;} return 0; } }",
    "squirrel": "function f(xs){foreach(x in xs){if(x<0)continue;}return 0;}",
    "starlark": "def f(xs):\n for x in xs:\n  if x < 0:\n   continue\n return 0\n",
    "swift": "func f(_ xs:[Int]) -> Int {\n for x in xs { if x < 0 { continue } }\n return 0\n}",
    "tcl": "proc f {xs} {\n foreach x $xs {\n if {$x < 0} { continue }\n }\n return 0\n}\n",
    "typescript": "function f(xs:number[]){for(const x of xs){if(x<0) continue;} return 0;}",
    "v": "fn f(x int) int {\n for i in 0 .. x {\n  if i < 2 { continue }\n }\n return 0\n}",
    "zig": "fn f(xs: []const i32) i32 { for (xs) |x| { if(x<0) continue; } return 0; }",
}
for language in ["c", "cpp", "glsl", "hlsl", "objc", "cuda", "arduino", "d", "nqc", "ispc"]:
    SAMPLES[language] = "int f(int n){for(int i=0;i<n;i++){if(i<1) continue;} return 0;}"
SAMPLES["tsx"] = SAMPLES["typescript"]


def trace(lang, source, *, module=False):
    root, _ = polyglot.parse(lang, source)
    scope = root
    if not module:
        scope = next(
            node
            for node, symbol in polyglot.index(root, "sample", lang)
            if symbol["kind"] in {"function", "method"}
        )
    return build_flow(scope, "sample", source, lang)


def edges(graph):
    labels = {node["id"]: node["label"] for node in graph["nodes"]}
    return {
        (labels[edge["source"]], edge["kind"], labels[edge["target"]]) for edge in graph["edges"]
    }


class PolyflowTests(unittest.TestCase):
    def test_each_supported_grammar(self):
        self.assertEqual(set(SAMPLES), FLOW_LANGUAGES)
        for lang, source in SAMPLES.items():
            with self.subTest(language=lang):
                graph = trace(lang, source)
                self.assertEqual([], graph["warnings"])
                nodes = graph["nodes"]
                ids = {node["id"]: node["kind"] for node in nodes}
                self.assertEqual(len(nodes), len(ids))
                self.assertTrue(
                    {"entry", "loop", "condition", "return", "exit"} <= set(ids.values())
                )
                self.assertTrue(
                    all(1 <= n["line"] <= n["end"] <= len(source.splitlines()) for n in nodes)
                )
                links = {(ids[e["source"]], ids[e["target"]]) for e in graph["edges"]}
                self.assertIn(("loop", "condition"), links)
                self.assertIn(("loop", "return"), links)
                self.assertIn(("return", "exit"), links)
                self.assertEqual(2, sum(ids[e["source"]] == "condition" for e in graph["edges"]))

    def test_counted_loop_continues_through_update(self):
        graph = trace(
            "typescript",
            """function score(xs: number[]) {
            let sum = 0;
            for (let i=0; i<xs.length; i++) {
                if (xs[i]<0) continue;
                if (xs[i]>9) break;
                sum += xs[i];
            }
            return sum;
        }""",
        )
        self.assertFalse(graph["warnings"])
        links = edges(graph)
        loop = "for (let i=0; i<xs.length; i++)"
        self.assertIn(("let i=0;", "next", loop), links)
        self.assertIn(("continue;", "continue", "i++"), links)
        self.assertIn(("sum += xs[i];", "next", "i++"), links)
        self.assertIn(("i++", "back", loop), links)
        self.assertIn(("break;", "break", "return sum;"), links)
        self.assertIn((loop, "false", "return sum;"), links)

    def test_if_else_terminates_each_arm(self):
        graph = trace(
            "javascript",
            """function f(x) {
            if(x) return 1;
            else if(y) throw new Error();
            else return 2;
            unreachable();
        }""",
        )
        links = edges(graph)
        self.assertIn(("if (x)", "false", "if (y)"), links)
        self.assertIn(("if (y)", "true", "throw new Error();"), links)
        self.assertIn(("throw new Error();", "raise", "Exception"), links)
        self.assertIn(("return 2;", "return", "Exit"), links)
        self.assertFalse(any("unreachable" in n["label"] for n in graph["nodes"]))

    def test_nested_loops_consume_their_own_breaks(self):
        graph = trace(
            "c",
            """int f(int x) {
            while(x) {
                while(1){ if(x==2) return 1; break; }
                x--;
            }
            return 0;
        }""",
        )
        links = edges(graph)
        self.assertIn(("break;", "break", "x--;"), links)
        self.assertNotIn(("while(1)", "false", "x--;"), links)
        self.assertIn(("x--;", "back", "while(x)"), links)
        self.assertIn(("return 1;", "return", "Exit"), links)

    def test_do_while_tests_after_the_body(self):
        graph = trace("c", "int f(int n){do{n--;if(n>2)continue;}while(n>0);return n;}")
        links = edges(graph)
        self.assertIn(("do", "next", "n--;"), links)
        self.assertIn(("continue;", "continue", "while (n>0)"), links)
        self.assertIn(("while (n>0)", "back", "do"), links)
        self.assertIn(("while (n>0)", "false", "return n;"), links)

    def test_lua_repeat_until_inverts_the_back_edge(self):
        graph = trace("lua", "function f(n) repeat n=n-1 until n==0 return n end")
        links = edges(graph)
        self.assertIn(("until n==0", "back", "repeat"), links)
        self.assertIn(("until n==0", "true", "return n"), links)

    def test_arrow_expression_has_implicit_return(self):
        graph = trace("javascript", "const plusOne = x => x+1;")
        self.assertEqual(["entry", "return", "exit"], [n["kind"] for n in graph["nodes"]])
        self.assertIn(("plusOne()", "next", "x+1"), edges(graph))
        self.assertIn(("x+1", "return", "Exit"), edges(graph))

    def test_infinite_loops_have_no_false_exit(self):
        examples = {
            "go": "package p\nfunc f(){for { tick() }; unreachable()}",
            "rust": "fn f(){loop { tick(); } unreachable();}",
            "javascript": "function f(){for (;;) { tick(); } unreachable();}",
            "java": "class C { void f(){while(true){ tick(); } unreachable();} }",
        }
        for lang, source in examples.items():
            with self.subTest(lang=lang):
                graph = trace(lang, source)
                self.assertFalse(graph["warnings"])
                self.assertEqual(
                    ["entry", "loop", "statement"], [n["kind"] for n in graph["nodes"]]
                )

    def test_module_skips_declarations_and_nested_returns(self):
        graph = trace(
            "javascript", "function f(){ return 4; } let x = () => {return 1;}; f();", module=True
        )
        self.assertEqual(
            ["entry", "statement", "statement", "exit"], [n["kind"] for n in graph["nodes"]]
        )
        self.assertIn(("f();", "next", "Exit"), edges(graph))
        self.assertFalse(trace("javascript", "function f(){}", module=True)["nodes"])

    def test_unsupported_control_does_not_guess_fallthrough(self):
        graph = trace("javascript", "function f(x){switch(x){case 0: return 0;} later();}")
        self.assertTrue(graph["warnings"])
        self.assertEqual(["entry", "unresolved"], [n["kind"] for n in graph["nodes"]])

    def test_malformed_source_and_unsupported_grammar(self):
        for lang, source in [("javascript", "if ( {"), ("json", '{"hello": 2}')]:
            with self.subTest(lang=lang):
                graph = trace(lang, source, module=True)
                self.assertFalse(graph["nodes"])
                self.assertFalse(graph["edges"])
                self.assertTrue(graph["warnings"])
