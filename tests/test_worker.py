"""Exercise the process boundary without waiting for real parser stalls."""

import json
import unittest
from unittest.mock import patch

from atlas.worker import AnalysisWorker


class WorkerTests(unittest.TestCase):
    def setUp(self):
        self.worker = AnalysisWorker()
        self.addCleanup(self.worker.close)

    def check_request(self):
        payload = {"files": [{"path": "lib.js", "text": "function sample() {}"}]}
        result = json.loads(self.worker.request("analyze", json.dumps(payload).encode()))
        self.assertEqual(result["architecture"]["nodes"][0]["label"], "sample")

    def test_bad_input_and_stopped_process_recover_on_next_request(self):
        with self.assertRaises(ValueError):
            self.worker.request("analyze", b'{"files":[]}')
        self.check_request()
        process = self.worker.process
        process.terminate()
        process.join(timeout=3)
        self.assertFalse(process.is_alive())
        self.check_request()
        self.assertIsNot(self.worker.process, process)

    def test_timeout_replaces_the_worker(self):
        self.check_request()
        process = self.worker.process
        with (
            patch.object(self.worker.connection, "poll", return_value=False),
            self.assertRaisesRegex(ValueError, "timed out"),
        ):
            self.check_request()
        self.assertFalse(process.is_alive())
        self.check_request()
        self.assertIsNot(self.worker.process, process)
