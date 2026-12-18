from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

from pharma_workbench import db, pipeline, web


class WebTests(unittest.TestCase):
    def test_api_and_index(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            conn = db.connect(Path(temp) / "test.db")
            db.init_schema(conn)
            pipeline.migrate_all(conn)
            conn.close()

            server = web.create_server("127.0.0.1", 0, Path(temp) / "test.db")
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                port = server.server_address[1]
                base = f"http://127.0.0.1:{port}"
                with urllib.request.urlopen(base + "/api/health", timeout=5) as response:
                    self.assertEqual(response.status, 200)
                with urllib.request.urlopen(base + "/api/overview", timeout=5) as response:
                    overview = json.load(response)
                self.assertEqual(overview["training"]["status"]["completed"], 537)
                with urllib.request.urlopen(
                    base + "/api/training/exceptions?page_size=5", timeout=5
                ) as response:
                    exceptions = json.load(response)
                self.assertEqual(exceptions["total"], 60)
                self.assertEqual(len(exceptions["items"]), 5)
                with urllib.request.urlopen(base + "/", timeout=5) as response:
                    self.assertEqual(response.status, 200)
                    self.assertIn("药企数据迁移实施工作台", response.read().decode("utf-8"))
            finally:
                server.shutdown()
                server.server_close()
                thread.join(timeout=5)


if __name__ == "__main__":
    unittest.main()
