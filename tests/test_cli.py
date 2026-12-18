from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent


class CliTests(unittest.TestCase):
    def test_migrate_and_validate(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            database = Path(temp) / "test.db"
            env = {"PYTHONIOENCODING": "utf-8", "PYTHONUTF8": "1"}
            command = [
                sys.executable,
                "-m",
                "pharma_workbench",
                "migrate",
                "--dataset",
                "all",
                "--db",
                str(database),
            ]
            result = subprocess.run(
                command,
                cwd=BASE_DIR,
                capture_output=True,
                text=True,
                encoding="utf-8",
                env={**os.environ, **env},
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("training 迁移完成", result.stdout)
            self.assertIn("visits 迁移完成", result.stdout)

            validate = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pharma_workbench",
                    "validate",
                    "--db",
                    str(database),
                ],
                cwd=BASE_DIR,
                capture_output=True,
                text=True,
                encoding="utf-8",
                env={**os.environ, **env},
            )
            self.assertEqual(validate.returncode, 0, validate.stderr)
            self.assertIn("17/17 通过", validate.stdout)

            status = subprocess.run(
                [
                    sys.executable,
                    "-m",
                    "pharma_workbench",
                    "status",
                    "--db",
                    str(database),
                    "--reference-date",
                    "2026-12-17",
                ],
                cwd=BASE_DIR,
                capture_output=True,
                text=True,
                encoding="utf-8",
                env={**os.environ, **env},
            )
            self.assertEqual(status.returncode, 0, status.stderr)
            self.assertIn("逾期 235", status.stdout)


if __name__ == "__main__":
    unittest.main()
