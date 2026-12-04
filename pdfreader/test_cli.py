import json
import os
import sys
import unittest
from io import BytesIO, StringIO
from unittest.mock import patch

from . import cli


SAMPLES_DIR = os.path.join(
    os.path.dirname(os.path.dirname(__file__)),
    "doc",
    "examples",
    "pdfs",
)


class _Stdin(object):
    def __init__(self, data):
        self.buffer = BytesIO(data)


def _sample(name):
    with open(os.path.join(SAMPLES_DIR, name), "rb") as source:
        return source.read()


class CLITests(unittest.TestCase):

    def run_cli(self, argv, stdin=None):
        stdout = StringIO()
        stderr = StringIO()
        stdin = _Stdin(stdin) if stdin is not None else sys.stdin
        with patch.object(sys, "stdin", stdin), \
                patch.object(sys, "stdout", stdout), \
                patch.object(sys, "stderr", stderr):
            status = cli.main(argv)
        return status, stdout.getvalue(), stderr.getvalue()

    def test_json_report_is_versioned_and_honors_page_selection(self):
        status, output, error = self.run_cli([
            "--json", "--pages", "2", os.path.join(SAMPLES_DIR, "library-annual-report.pdf")
        ])

        self.assertEqual(0, status)
        self.assertEqual("", error)
        report = json.loads(output)
        self.assertEqual("pdfreader.cli", report["schema"])
        self.assertEqual(2, report["schema_version"])
        self.assertEqual(12, report["document"]["page_count"])
        self.assertEqual([2], report["selected_pages"])
        self.assertEqual([2], [page["number"] for page in report["pages"]])
        self.assertTrue(report["pages"][0]["text"])
        self.assertIsNone(report["diagnostics"])
        self.assertIsNone(report["cache_statistics"])

    def test_stdin_and_explicit_output_path(self):
        output_path = os.path.join(self.id().replace(".", "-") + ".json")
        try:
            status, output, error = self.run_cli([
                "--json", "--output", output_path, "-"],
                stdin=_sample("library-annual-report.pdf"),
            )
            self.assertEqual(0, status)
            self.assertEqual("", output)
            self.assertEqual("", error)
            with open(output_path, "r") as result:
                report = json.load(result)
            self.assertEqual("stdin", report["input"]["kind"])
        finally:
            if os.path.exists(output_path):
                os.remove(output_path)

    def test_images_and_annotations_are_safe_summaries(self):
        status, image_output, error = self.run_cli([
            "--json", os.path.join(SAMPLES_DIR, "little-heron-lighthouse-images.pdf")
        ])
        self.assertEqual(0, status)
        self.assertEqual("", error)
        image_report = json.loads(image_output)
        image = image_report["pages"][0]["images"][0]
        self.assertIn("encoded_sha256", image)
        self.assertNotIn("data", image)
        self.assertNotIn("stream", image)

        status, annotation_output, error = self.run_cli([
            "--json", os.path.join(SAMPLES_DIR, "annotated-garden-notice.pdf")
        ])
        self.assertEqual(0, status)
        self.assertEqual("", error)
        annotations = json.loads(annotation_output)["pages"][0]["annotations"]
        self.assertEqual(3, len(annotations))
        uris = [
            item["action"]["uri"] for item in annotations
            if "action" in item and "uri" in item["action"]
        ]
        self.assertIn("http://example.com", uris)

    def test_form_content_is_included_without_merging_form_names(self):
        status, output, error = self.run_cli([
            "--json", "--pages", "1",
            os.path.join(SAMPLES_DIR, "maple-hollow-registration-packet.pdf"),
        ])
        self.assertEqual(0, status)
        self.assertEqual("", error)
        page = json.loads(output)["pages"][0]
        self.assertIn("Expiration Date", page["text"])
        self.assertTrue(page["forms"])
        self.assertEqual("Fm1", page["forms"][0]["name"])

    def test_diagnostics_and_cache_statistics_are_opt_in(self):
        status, output, error = self.run_cli([
            "--json", "--diagnostics", "--cache-stats",
            os.path.join(SAMPLES_DIR, "library-annual-report.pdf"),
        ])
        self.assertEqual(0, status)
        self.assertEqual("", error)
        report = json.loads(output)
        self.assertIsInstance(report["diagnostics"], list)
        self.assertIsInstance(report["cache_statistics"], dict)
        self.assertIn("document", report["cache_statistics"])

    def test_invalid_page_selection_and_missing_input_are_nonzero(self):
        status, output, error = self.run_cli([
            "--json", "--pages", "0",
            os.path.join(SAMPLES_DIR, "library-annual-report.pdf"),
        ])
        self.assertEqual(2, status)
        self.assertEqual("", output)
        self.assertIn("page numbers start at 1", error)

        status, output, error = self.run_cli([
            "missing-file.pdf"
        ])
        self.assertEqual(2, status)
        self.assertEqual("", output)
        self.assertIn("input file does not exist", error)
        self.assertNotIn("missing-file.pdf", error)

    def test_output_path_cannot_replace_input_pdf(self):
        input_path = os.path.join(SAMPLES_DIR, "library-annual-report.pdf")
        status, output, error = self.run_cli([
            "--json", "--output", input_path, input_path
        ])
        self.assertEqual(2, status)
        self.assertEqual("", output)
        self.assertIn("output path must differ", error)


if __name__ == "__main__":
    unittest.main()
