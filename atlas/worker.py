"""Run native grammars in a replaceable process, outside the HTTP thread.

One worker serves consecutive requests under the launcher's analysis lock.
Only JSON enters the worker. No user source becomes a command or module.
"""

import json
import multiprocessing as mp

from .engine import detail, project


def _run(connection):
    try:
        while True:
            try:
                action, payload = connection.recv()
            except EOFError:
                break
            try:
                data = json.loads(payload)
                if action in {"analyze", "review"}:
                    result = project(
                        data["files"],
                        progress=lambda name: connection.send(("file", name)),
                        review_only=action == "review",
                    )
                elif action == "walk":
                    from .walk import walk

                    result = walk(
                        data["path"],
                        data["text"],
                        data["scope"],
                        data.get("inputs"),
                        data.get("sources"),
                    )
                else:
                    result = detail(
                        data["view"],
                        data["path"],
                        data["text"],
                        data["scope"],
                        data.get("language"),
                        data.get("route"),
                        data.get("offset", 0),
                    )
                connection.send(("result", json.dumps(result, separators=(",", ":")).encode()))
            except (SyntaxError, ValueError, LookupError, OverflowError, RecursionError) as exc:
                connection.send(("error", str(exc)))
            except (AttributeError, TypeError, RuntimeError, MemoryError, OSError):
                connection.send(("error", "The source could not be analyzed. Try a smaller file."))
    finally:
        connection.close()


class AnalysisWorker:
    def __init__(self):
        self.process = None
        self.connection = None

    def open(self):
        if self.process and self.process.is_alive():
            return
        self.close()
        context = mp.get_context("spawn")
        self.connection, child = context.Pipe()
        self.process = context.Process(target=_run, args=(child,), daemon=True)
        self.process.start()
        child.close()

    def close(self):
        if self.connection:
            self.connection.close()
            self.connection = None
        if self.process:
            if self.process.is_alive():
                self.process.terminate()
            self.process.join(timeout=2)
            self.process = None

    def request(self, action, payload):
        self.open()
        current = None
        try:
            self.connection.send((action, payload))
            while self.connection.poll(8 if current else 35 if action == "analyze" else 12):
                kind, value = self.connection.recv()
                if kind == "file":
                    current = value
                    continue
                if kind == "error":
                    raise ValueError(value)
                return value
        except (EOFError, OSError) as exc:
            self.close()
            raise ValueError("The parser stopped. Retry with a smaller selection.") from exc
        self.close()
        subject = current or "this selection"
        raise ValueError(
            f"Parsing timed out for {subject}. Try a smaller selection or another grammar."
        )
