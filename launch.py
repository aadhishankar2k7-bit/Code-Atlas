"""Start the offline Code Atlas app. Run with --serve for a persistent server."""

import argparse
import atexit
import json
import multiprocessing
import os
import platform
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from atlas.assistant import ask
from atlas.catalog import CATALOG
from atlas.engine import project
from atlas.history import inspect_session
from atlas.live import Sessions
from atlas.worker import AnalysisWorker

ROOT = Path(__file__).resolve().parent
WEB = ROOT / "web"
STATIC = {"/" + p.relative_to(WEB).as_posix(): p for p in WEB.rglob("*") if p.is_file()}
STATIC["/"] = WEB / "index.html"
TYPES = {
    ".js": "text/javascript",
    ".css": "text/css",
    ".woff2": "font/woff2",
    ".html": "text/html; charset=utf-8",
    ".svg": "image/svg+xml",
}
LOCK = threading.Lock()
WORKER = AnalysisWorker()
LIVE = Sessions()
atexit.register(WORKER.close)


def example(mixed=False):
    base = ROOT / ("poly-example" if mixed else "example")
    return project(
        [
            {"path": p.relative_to(base).as_posix(), "text": p.read_text("utf-8")}
            for p in sorted(base.rglob("*"))
            if p.is_file() and not p.is_symlink() and "__pycache__" not in p.parts
        ]
    )


class Handler(BaseHTTPRequestHandler):
    """Only serve bundled assets and same-origin, in-memory analysis requests."""

    def log_message(self, *args):
        pass

    def allowed(self):
        host = f"127.0.0.1:{self.server.server_port}"
        invalid_post = self.command == "POST" and (
            self.headers.get("Origin") != "http://" + host
            or self.headers.get_content_type() != "application/json"
        )
        if self.headers.get("Host") != host or invalid_post:
            self.send_error(403)
            # On Windows a close with unread bytes can reset the connection
            # before the peer receives the 403. Discard small bodies without
            # parsing them, with a short deadline for incomplete requests.
            if self.command == "POST":
                try:
                    self.connection.settimeout(0.25)
                    size = int(self.headers.get("Content-Length", "0"))
                    if 0 < size <= 65536:
                        self.rfile.read(size)
                except (ValueError, OSError):
                    pass
            return False
        self.server.last_seen = time.monotonic()
        return True

    def send(self, body, content_type, code=200):
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' blob:; "
            "style-src 'self' 'unsafe-inline'; script-src 'self'; "
            "object-src 'none'; base-uri 'none'; frame-ancestors 'none'",
        )
        try:
            self.end_headers()
            self.wfile.write(body)
        except ConnectionError:
            pass

    def output(self, obj, code=200):
        self.send(json.dumps(obj, separators=(",", ":")).encode(), "application/json", code)

    def do_GET(self):
        if not self.allowed():
            return
        if self.path in ("/api/example", "/api/mixed"):
            with LOCK:
                self.output(
                    {
                        **example(self.path == "/api/mixed"),
                        "version": platform.python_version(),
                        "catalog": CATALOG,
                        "watch": getattr(self.server, "initial", None),
                    }
                )
        elif self.path in STATIC:
            path = STATIC[self.path]
            self.send(path.read_bytes(), TYPES.get(path.suffix, "text/plain"))
        else:
            self.send_error(404)

    def do_POST(self):
        if not self.allowed():
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if size <= 0 or size > 32 * 1024 * 1024:
                raise ValueError("Invalid request size. Open a smaller folder.")
            payload = self.rfile.read(size)
            if self.path == "/api/alive":
                self.output({})
                return
            if self.path == "/api/choose":
                self.output(LIVE.choose())
                return
            if self.path == "/api/watch":
                self.output(LIVE.read(json.loads(payload)))
                return
            if self.path == "/api/history":
                self.output(inspect_session(LIVE, json.loads(payload)))
                return
            if self.path == "/api/assistant":
                self.output(ask(json.loads(payload)))
                return
            if self.path not in ("/api/analyze", "/api/detail", "/api/walk", "/api/review"):
                self.send_error(404)
                return
            with LOCK:
                result = WORKER.request(self.path.split("/")[-1], payload)
            self.send(result, "application/json")
        except (SyntaxError, ValueError, OverflowError, RecursionError) as exc:
            self.output({"error": str(exc)}, 400)
        except (KeyError, AttributeError, TypeError):
            self.output({"error": "Invalid input for analysis."}, 400)
        except (MemoryError, OSError, RuntimeError, IndexError):
            self.output({"error": "Analysis failed. Try a smaller selection of source files."}, 500)


def open_window(url):
    if sys.platform == "win32":
        for location in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
            for binary in (
                "Microsoft/Edge/Application/msedge.exe",
                "Google/Chrome/Application/chrome.exe",
            ):
                path = Path(os.environ.get(location, "")) / binary
                if path.is_absolute() and path.is_file():
                    try:
                        subprocess.Popen([str(path), "--app=" + url, "--window-size=1480,930"])
                        return
                    except OSError:
                        pass
    webbrowser.open(url)


def main():
    parser = argparse.ArgumentParser(description="Code Atlas • local code visualizer")
    parser.add_argument(
        "--serve", action="store_true", help="Keep serving without opening a window"
    )
    parser.add_argument(
        "--no-window", action="store_true", help="Skip opening a browser, keep idle shutdown"
    )
    parser.add_argument("--port", type=int, default=0, help="Loopback port (default: automatic)")
    parser.add_argument("--watch", type=Path, help="Open and monitor a local project directory")
    parser.add_argument("--select", help="Relative source file to focus inside --watch")
    parser.add_argument("--line", type=int, default=1, help="Focus a symbol at this line")
    parser.add_argument("--editor", choices=("vscode", "vscode-insiders"), default="vscode")
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), Handler) as server:
        WORKER.open()
        if args.watch:
            server.initial = LIVE.register(args.watch)
            server.initial["editorScheme"] = args.editor
            if args.select:
                server.initial.update(select=args.select.replace("\\", "/"), line=max(1, args.line))
        server.last_seen = time.monotonic()
        server.timeout = 2
        url = f"http://127.0.0.1:{server.server_port}/"
        if sys.stdout:
            print("Code Atlas:", url, flush=True)
        if not args.serve and not args.no_window:
            open_window(url)
        try:
            while args.serve or time.monotonic() - server.last_seen < 150:
                server.handle_request()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
