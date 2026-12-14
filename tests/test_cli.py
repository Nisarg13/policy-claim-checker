"""End-to-end tests for the command line from outside the project folder."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class CommandLineTests(unittest.TestCase):
    """Check file input, Unicode, JSON and errors in fresh Python processes."""

    def test_cli_reports_bad_input_without_a_traceback(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            invalid = Path(folder) / "invalid.txt"
            invalid.write_bytes(b"\xff\xfe")
            for args in [
                ["policy"],
                ["--files"],
                ["--files", "absent", "absent"],
                ["--files", str(invalid), str(invalid)],
            ]:
                with self.subTest(args=args):
                    result = subprocess.run(
                        [sys.executable, ROOT / "checker.py", *args],
                        cwd=folder,
                        capture_output=True,
                    )
                    self.assertEqual(result.returncode, 2)
                    self.assertIn(b"error:", result.stderr)
                    self.assertNotIn(b"Traceback", result.stderr)

    def test_unicode_output_with_legacy_redirected_encoding(self) -> None:
        text = "The fee is ₹10."
        out = subprocess.check_output(
            [sys.executable, ROOT / "checker.py", text, text],
            env={**os.environ, "PYTHONIOENCODING": "cp1252"},
        )
        self.assertIn(f"[supported] {text}", out.decode("utf-8"))

    def test_cli_reads_utf8_files_and_writes_json(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            reference = Path(folder) / "policy.txt"
            answer = Path(folder) / "answer.txt"
            reference.write_text("The fee is £8.", encoding="utf-8-sig")
            answer.write_text("The fee is £9.", encoding="utf-8")
            output = subprocess.check_output(
                [sys.executable, ROOT / "checker.py", "--files", reference, answer, "--json"],
                cwd=folder,
                text=True,
            )
            self.assertEqual(json.loads(output)["claims"][0]["verdict"], "contradicted")

    def test_default_examples_work_from_another_directory(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            output = subprocess.check_output(
                [sys.executable, ROOT / "checker.py", "--json"], cwd=folder, text=True
            )
        reports = json.loads(output)
        cases = json.loads((ROOT / "examples.json").read_text(encoding="utf-8"))
        self.assertEqual(list(reports), [case["name"] for case in cases])
        for case in cases:
            with self.subTest(case=case["name"]):
                claims = reports[case["name"]]["claims"]
                self.assertEqual([claim["verdict"] for claim in claims], case["expected"])
