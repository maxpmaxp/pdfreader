"""The command line report lists what the parser repaired."""
import io
import json
import unittest
from io import StringIO
from unittest.mock import patch

from . import SafetyLimits, _malformed, cli


class CommandLineTests(unittest.TestCase):

    def run_cli(self, argv, stdin):
        class Stdin(object):
            buffer = io.BytesIO(stdin)

            def fileno(self):
                raise io.UnsupportedOperation("fileno")

        out, err = StringIO(), StringIO()
        with patch("sys.stdin", Stdin()), patch("sys.stdout", out), patch("sys.stderr", err):
            status = cli.main(argv)
        return status, out.getvalue(), err.getvalue()

    def test_json_report_has_the_recovery_section(self):
        status, out, _ = self.run_cli(["--json", "-"], _malformed.build_pdf())
        self.assertEqual(0, status)
        recovery = json.loads(out)["recovery"]
        self.assertEqual(
            {"recovered": False, "objects_scanned": 0, "bytes_scanned": 0, "dropped": 0, "events": []},
            recovery)

    def test_damaged_file_is_reported_in_both_formats(self):
        data = _malformed.build_pdf(startxref=3)
        status, out, _ = self.run_cli(["--json", "-"], data)
        self.assertEqual(0, status)
        recovery = json.loads(out)["recovery"]
        self.assertTrue(recovery["recovered"])
        self.assertEqual("xref_rebuilt", recovery["events"][0]["kind"])
        status, out, _ = self.run_cli(["-"], data)
        self.assertEqual(0, status)
        self.assertIn("Recovery:\n  xref_rebuilt: ", out)
        self.assertIn("(5 objects)", out)

    def test_clean_file_has_no_recovery_section_in_the_human_report(self):
        status, out, _ = self.run_cli(["-"], _malformed.build_pdf())
        self.assertEqual(0, status)
        self.assertNotIn("Recovery", out)

    def test_a_reached_limit_is_named_and_not_a_damaged_page_tree(self):
        data = _malformed.many_objects(50)
        with patch("pdfreader.document.normalize_safety_limits",
                   return_value=SafetyLimits(max_objects=10)):
            status, out, err = self.run_cli(["--json", "-"], data)
        self.assertEqual(cli.EXIT_MALFORMED, status)
        self.assertEqual("", out)
        self.assertIn("safety limit", err)
        self.assertIn("max_objects", err)


if __name__ == "__main__":
    unittest.main()
