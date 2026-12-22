"""End-to-end checks on the example and imported, in-memory projects."""

import base64
import json
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path

import launch
from atlas.engine import detail, project


class EngineTests(unittest.TestCase):
    def test_example_links_and_scopes(self):
        sample = launch.example()
        self.assertEqual(len(sample["project"]["nodes"]), 6)
        self.assertEqual(len(sample["project"]["edges"]), 5)
        graph = sample["architecture"]
        index = {n["id"]: n for n in graph["nodes"]}
        process = next(n for n in index.values() if n["label"] == "process_order")
        outgoing = {
            index[e["target"]]["label"] for e in graph["edges"] if e["source"] == process["id"]
        }
        self.assertEqual(outgoing, {"line_total", "in_stock", "Order", "receipt"})
        args = (process["file"], sample["sources"][process["file"]], process["id"])
        flow = detail("flow", *args)
        self.assertSetEqual(
            {e["kind"] for e in flow["edges"]},
            {"next", "true", "false", "back", "iterate", "done", "return"},
        )
        data = detail("data", *args)
        total = next(n["id"] for n in data["nodes"] if n["label"] == "total")
        self.assertEqual(
            {e["kind"] for e in data["edges"] if total in {e["source"], e["target"]}},
            {"reads", "defines", "modifies"},
        )
        self.assertFalse(any(n["kind"] == "unresolved" for n in data["nodes"]))

    def test_declared_encoding_and_partial_syntax_failure(self):
        source = b"# coding: latin-1\r\nx = 'caf\xe9'\r\n"
        result = project(
            [
                {"path": "coffee.py", "bytes": base64.b64encode(source).decode("ascii")},
                {"path": "oops.py", "text": "def invalid("},
            ]
        )
        self.assertIn("café", result["sources"]["coffee.py"])
        self.assertEqual(len(result["issues"]), 1)
        self.assertEqual(result["issues"][0]["file"], "oops.py")
        self.assertEqual(len(result["project"]["nodes"]), 1)

    def test_no_execution_or_disk_mutation(self):
        with tempfile.TemporaryDirectory() as directory:
            sentinel = Path(directory) / "never_created"
            path = Path(directory) / "example.py"
            source = f"from pathlib import Path\nPath({str(sentinel)!r}).touch()\n"
            path.write_text(source, encoding="utf-8")
            memory = path.read_bytes()
            result = project([{"path": path.name, "bytes": base64.b64encode(memory)}])
            for view in ("flow", "data"):
                detail(view, path.name, result["sources"][path.name], "file:example.py")
            self.assertEqual(memory, path.read_bytes())
            self.assertFalse(sentinel.exists())

    def test_conditional_imports_and_inherited_constructors(self):
        result = project(
            [
                {"path": "utils.py", "text": "def len(x): return 77"},
                {
                    "path": "main.py",
                    "text": """
if False:
    from utils import len
def size(items):
    return len(items)
class Base:
    def __new__(cls): return object()
class Child(Base):
    def run(self): pass
def use(): Child().run()
""",
                },
            ]
        )
        arch = result["architecture"]
        calls = [e["target"] for e in arch["edges"] if e["kind"] == "calls"]
        self.assertFalse(any(c.endswith((":run", ":len")) for c in calls))
        self.assertTrue(any(c.endswith(":Child") for c in calls))

    def test_no_private_or_absolute_paths(self):
        for path in ("../hello.py", "C:/hello.py", "/root/hello.py", "main.unsupported"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                project([{"path": path, "text": "x = 5"}])
        with self.assertRaises(ValueError):
            detail("flow", "script.py", "x = 1", "unknown")


class LocalServerTests(unittest.TestCase):
    def test_only_bundled_assets_and_same_origin_posts(self):
        with launch.ThreadingHTTPServer(("127.0.0.1", 0), launch.Handler) as server:
            port = server.server_port
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:

                def send(verb, path, headers):
                    conn = HTTPConnection("127.0.0.1", port, timeout=3)
                    data = {"files": [{"path": "main.py", "text": "def demo(): pass"}]}
                    conn.request(verb, path, json.dumps(data) if verb == "POST" else None, headers)
                    response = conn.getresponse()
                    output = response.status, response.read()
                    conn.close()
                    return output

                self.assertEqual(send("GET", "/", {})[0], 200)
                self.assertEqual(send("GET", "/../launch.py", {})[0], 404)
                self.assertEqual(send("GET", "/", {"Host": "other.test"})[0], 403)
                headers = {"Content-Type": "application/json", "Origin": "https://other.test"}
                self.assertEqual(send("POST", "/api/analyze", headers)[0], 403)
                headers["Origin"] = f"http://127.0.0.1:{port}"
                status, data = send("POST", "/api/analyze", headers)
                self.assertEqual(status, 200)
                self.assertEqual(json.loads(data)["architecture"]["nodes"][0]["label"], "demo")
            finally:
                server.shutdown()
                thread.join()
