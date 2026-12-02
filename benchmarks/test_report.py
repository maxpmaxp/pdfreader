import io
import json
import os
import tempfile
import unittest
from unittest import mock

from benchmarks.report import main, render_report


def _result(sha, schema_version=2, platform="test-platform"):
    return {
        "cases": {
            "case": {
                "facts": {"page_count": 1},
                "fixture_sha256": "fixture",
                "max_rss_bytes": 100,
                "median_seconds": 2.0,
                "python_peak_bytes": 200,
                "semantic_sha256": "same",
            }
        },
        "configuration": {
            "check_only": False,
            "memory_sample": True,
            "repeat": 3,
        },
        "environment": {
            "fixture_sha256": {"fixture.pdf": "fixture"},
            "implementation": "CPython",
            "platform": platform,
            "python_version": "3.14.10",
        },
        "revision": {"sha": sha},
        "schema_version": schema_version,
        "workload": {
            "cases": [
                {"fixture": "fixture.pdf", "name": "case", "operation": "parse"}
            ],
            "external_pages": None,
            "external_random_count": None,
            "measurement": "runtime-and-memory",
            "python_hash_seed": "0",
            "repeat": 3,
        },
    }


class ReportTests(unittest.TestCase):

    def test_reports_metadata_and_relative_changes(self):
        candidate = _result("candidate")
        candidate["revision"]["head_sha"] = "head"
        candidate["cases"]["case"]["median_seconds"] = 1.0
        report = render_report(candidate, _result("base"), "master base")

        self.assertIn("Candidate revision: `candidate; PR head head`", report)
        self.assertIn("Baseline (master base) revision: `base`", report)
        self.assertIn("-50.0%", report)
        self.assertIn("match", report)

    def test_reports_missing_baseline_as_advisory(self):
        report = render_report(_result("candidate"))

        self.assertIn("no retained exact `master` result", report)
        self.assertIn("Measurements are advisory", report)

    def test_reports_incomparable_baseline_without_failing(self):
        report = render_report(
            _result("candidate"), _result("base", platform="other-platform")
        )

        self.assertIn("retained result was not comparable", report)
        self.assertIn("Measurements are advisory", report)

    def test_reports_malformed_baseline_without_failing(self):
        report = render_report(_result("candidate"), {})

        self.assertIn("retained result was not comparable", report)
        self.assertIn("Measurements are advisory", report)

    def test_reports_null_baseline_revision_without_failing(self):
        baseline = _result("base")
        baseline["revision"] = None

        report = render_report(_result("candidate"), baseline)

        self.assertIn("retained result was not comparable", report)
        self.assertIn("Measurements are advisory", report)

    def test_reports_invalid_baseline_revision_without_failing(self):
        baseline = _result("base")
        baseline["revision"] = "invalid"

        report = render_report(_result("candidate"), baseline)

        self.assertIn("retained result was not comparable", report)
        self.assertIn("Measurements are advisory", report)

    def test_reports_structurally_incomplete_baseline_without_failing(self):
        baseline = _result("base")
        baseline["cases"] = {}

        report = render_report(_result("candidate"), baseline)

        self.assertIn("retained result was not comparable", report)
        self.assertIn("Measurements are advisory", report)

    def test_reports_invalid_numeric_baseline_without_failing(self):
        baseline = _result("base")
        baseline["cases"]["case"]["median_seconds"] = "invalid"

        report = render_report(_result("candidate"), baseline)

        self.assertIn("retained result was not comparable", report)
        self.assertIn("Measurements are advisory", report)

    def test_reports_unreadable_baseline_without_failing(self):
        with tempfile.NamedTemporaryFile(mode="w", delete=False) as candidate:
            json.dump(_result("candidate"), candidate)
            candidate_path = candidate.name
        with tempfile.NamedTemporaryFile(mode="w", delete=False) as baseline:
            baseline.write("not JSON")
            baseline_path = baseline.name
        try:
            output = io.StringIO()
            with mock.patch("sys.stdout", output):
                main([candidate_path, "--baseline", baseline_path])
            self.assertIn("could not be read", output.getvalue())
            self.assertIn("Measurements are advisory", output.getvalue())
        finally:
            os.unlink(candidate_path)
            os.unlink(baseline_path)

    def test_accepts_schema_v1_baseline(self):
        baseline = _result("base", schema_version=1)
        candidate = _result("candidate", schema_version=2)

        report = render_report(candidate, baseline)

        self.assertIn("| `case` |", report)


if __name__ == "__main__":
    unittest.main()
