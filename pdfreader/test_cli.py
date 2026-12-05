import io
import json
import logging
import os
import subprocess
import sys
import tempfile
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
    def __init__(self, data, fileno=None):
        self.buffer = BytesIO(data)
        self._fileno = fileno

    def fileno(self):
        if self._fileno is None:
            raise io.UnsupportedOperation("fileno")
        return self._fileno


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

    @unittest.skipIf(os.name == "nt", "POSIX descriptors")
    def test_output_path_cannot_replace_input_read_from_stdin(self):
        sample = _sample("library-annual-report.pdf")
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "a.pdf")
            link = os.path.join(directory, "link.pdf")
            hard = os.path.join(directory, "hard.pdf")
            with open(path, "wb") as target:
                target.write(sample)
            os.symlink(path, link)
            os.link(path, hard)
            for output in (path, link, hard):
                with open(path, "rb") as source:
                    stdin = _Stdin(sample, source.fileno())
                    with patch.object(sys, "stdin", stdin), \
                            patch.object(sys, "stderr", StringIO()) as stderr:
                        status = cli.main(["--json", "-o", output, "-"])
                self.assertEqual(cli.EXIT_USAGE, status)
                self.assertIn("output path must differ", stderr.getvalue())
                with open(path, "rb") as result:
                    self.assertEqual(sample, result.read())

            # A different file is fine, and so is a pipe-like stdin.
            other = os.path.join(directory, "report.json")
            with open(path, "rb") as source:
                with patch.object(sys, "stdin", _Stdin(sample, source.fileno())):
                    self.assertEqual(0, cli.main(["--json", "-o", other, "-"]))
            status, _, error = self.run_cli(
                ["--json", "-o", other, "-"], stdin=sample
            )
            self.assertEqual(0, status)

    def test_unencodable_report_does_not_touch_existing_output_file(self):
        with tempfile.TemporaryDirectory() as directory:
            path = os.path.join(directory, "existing.txt")
            with open(path, "wb") as target:
                target.write(b"keep me")
            with patch.object(cli, "human_report", return_value="bad \ud800\n"):
                status, output, error = self.run_cli([
                    "-o", path,
                    os.path.join(SAMPLES_DIR, "library-annual-report.pdf"),
                ])
            with open(path, "rb") as result:
                self.assertEqual(b"keep me", result.read())
        self.assertEqual(cli.EXIT_USAGE, status)
        self.assertEqual("", output)
        self.assertEqual(
            "pdfreader: writing output failed: text encoding error\n", error
        )

    def test_page_ranges_are_merged_without_being_expanded(self):
        self.assertEqual(
            [(1, 4), (10, 12)], cli._parse_page_ranges("1,3-4,2,10-12")
        )
        self.assertEqual([(1, 999999999)], cli._parse_page_ranges("1-999999999"))
        self.assertEqual([1, 3, 4], cli.parse_page_selection("4,1,3-4"))
        self.assertIsNone(cli._parse_page_ranges(None))

    def test_page_selection_accepts_only_ascii_digits(self):
        for spec in (
            "1_0", "+2", "-2", "\u0661", "\uff11", "1\u00a0", "\u00a01",
            "1\u2009", "0x1", "1e1", "1.0", "", " ", ",", "1,", "\n",
            "\u0661-\u0663", "1-\uff13",
        ):
            with self.subTest(spec=spec):
                with self.assertRaises(cli.CLIError):
                    cli._parse_page_ranges(spec)
        self.assertEqual([(10, 10)], cli._parse_page_ranges(" 10 "))
        self.assertEqual([(2, 5)], cli._parse_page_ranges("\t2 - 5"))
        self.assertEqual([(1, 1)], cli._parse_page_ranges("0001"))
        # beyond the interpreter's integer string limit
        self.assertEqual(1, len(cli._parse_page_ranges("1-" + "9" * 5000)))

    def test_invalid_page_selection_is_reported_with_exit_status_2(self):
        path = os.path.join(SAMPLES_DIR, "library-annual-report.pdf")
        for spec in ("", "1_0", "+2", "\u0661"):
            with self.subTest(spec=spec):
                status, output, error = self.run_cli(["--pages", spec, path])
                self.assertEqual(cli.EXIT_USAGE, status)
                self.assertEqual("", output)
                self.assertIn("invalid page selection", error)

    def test_echoed_page_selection_is_truncated(self):
        path = os.path.join(SAMPLES_DIR, "library-annual-report.pdf")
        status, output, error = self.run_cli(["--pages", "x" * 5000, path])
        self.assertEqual(cli.EXIT_USAGE, status)
        self.assertLess(len(error), 300)
        self.assertIn("'" + "x" * 80 + "...'", error)
        short = "x" * 80
        status, output, error = self.run_cli(["--pages", short, path])
        self.assertIn("'" + short + "'", error)

    def test_absurd_page_range_is_rejected_by_the_usage_error(self):
        path = os.path.join(SAMPLES_DIR, "library-annual-report.pdf")
        status, output, error = self.run_cli(
            ["--json", "--pages", "1-999999999", path]
        )
        self.assertEqual(cli.EXIT_USAGE, status)
        self.assertEqual("", output)
        self.assertIn("page 13 does not exist (document has 12 pages)", error)

        status, output, error = self.run_cli(
            ["--json", "--pages", "5-99999999999999999999", path]
        )
        self.assertEqual(cli.EXIT_USAGE, status)
        self.assertIn("page 13 does not exist", error)

        status, output, error = self.run_cli(
            ["--json", "--pages", "20-99999999999999999999", path]
        )
        self.assertEqual(cli.EXIT_USAGE, status)
        self.assertIn("page 20 does not exist", error)

    def test_in_range_selection_still_lists_pages(self):
        status, output, _ = self.run_cli([
            "--json", "--pages", "11-12,1",
            os.path.join(SAMPLES_DIR, "library-annual-report.pdf"),
        ])
        self.assertEqual(0, status)
        self.assertEqual([1, 11, 12], json.loads(output)["selected_pages"])

    def test_exit_codes_classify_the_failure(self):
        self.assertEqual(
            (0, 1, 2, 3, 4, 141),
            (cli.EXIT_OK, cli.EXIT_FAILURE, cli.EXIT_USAGE,
             cli.EXIT_ENCRYPTED, cli.EXIT_MALFORMED, cli.EXIT_BROKEN_PIPE),
        )
        sample = _sample("library-annual-report.pdf")
        for label, data in (
            ("empty", b""),
            ("not a pdf", b"not a pdf\n"),
            ("truncated", sample[: len(sample) // 2]),
        ):
            status, output, error = self.run_cli(["-"], stdin=data)
            self.assertEqual(cli.EXIT_MALFORMED, status, label)
            self.assertEqual("", output)
            self.assertIn("malformed", error)

    def test_unclassified_failures_keep_status_one(self):
        path = os.path.join(SAMPLES_DIR, "library-annual-report.pdf")
        for error in (RuntimeError("boom"), OSError(5, "I/O error")):
            with patch.object(cli, "build_report", side_effect=error):
                status, output, message = self.run_cli([path])
            self.assertEqual(cli.EXIT_FAILURE, status)
            self.assertEqual("", output)
            self.assertNotIn("boom", message)

    def test_encrypted_pdf_without_a_password_exits_three(self):
        status, output, error = self.run_cli(
            [os.path.join(SAMPLES_DIR, "encrypted-board-memo.pdf")]
        )
        self.assertEqual(cli.EXIT_ENCRYPTED, status)
        self.assertEqual("", output)
        self.assertIn("--password-file", error)

    def test_password_option_opens_and_never_echoes_the_password(self):
        path = os.path.join(SAMPLES_DIR, "encrypted-board-memo.pdf")
        status, output, error = self.run_cli(
            ["--json", "--password", "qwerty", path]
        )
        self.assertEqual(0, status)
        self.assertEqual("1.6", json.loads(output)["document"]["pdf_version"])
        self.assertEqual("", error)

        status, output, error = self.run_cli(
            ["--password", "wrong-secret", path]
        )
        self.assertEqual(cli.EXIT_ENCRYPTED, status)
        self.assertEqual("", output)
        self.assertIn("password is incorrect", error)
        self.assertNotIn("wrong-secret", error)

    def test_password_file_and_environment_variable(self):
        path = os.path.join(SAMPLES_DIR, "encrypted-board-memo.pdf")
        with tempfile.TemporaryDirectory() as directory:
            for content, expected in (
                (b"qwerty\n", 0), (b"qwerty\r\n", 0), (b"qwerty", 0),
                (b"wrong\n", cli.EXIT_ENCRYPTED),
                (b"qwerty\nsecond\n", cli.EXIT_USAGE),
                (b"\xff\xfe", cli.EXIT_USAGE),
                (b"x" * (64 * 1024 + 1), cli.EXIT_USAGE),
            ):
                password_path = os.path.join(directory, "password.txt")
                with open(password_path, "wb") as target:
                    target.write(content)
                status, output, error = self.run_cli(
                    ["--json", "--password-file", password_path, path]
                )
                self.assertEqual(expected, status, content[:10])
                self.assertNotIn("qwerty", error)
                self.assertNotIn(password_path, error)

            status, _, error = self.run_cli([
                "--password-file", os.path.join(directory, "missing"), path,
            ])
            self.assertEqual(cli.EXIT_USAGE, status)
            self.assertIn("password file does not exist", error)

        with patch.dict(os.environ, {"PDFREADER_TEST_PASSWORD": "qwerty"}):
            status, _, error = self.run_cli(
                ["--json", "--password-env", "PDFREADER_TEST_PASSWORD", path]
            )
        self.assertEqual(0, status)
        self.assertEqual("", error)

        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("PDFREADER_TEST_UNSET", None)
            status, _, error = self.run_cli(
                ["--password-env", "PDFREADER_TEST_UNSET", path]
            )
        self.assertEqual(cli.EXIT_USAGE, status)
        self.assertIn("not set", error)

    def test_password_sources_are_mutually_exclusive(self):
        stderr = StringIO()
        with patch.object(sys, "stderr", stderr):
            with self.assertRaises(SystemExit) as raised:
                cli.main(["--password", "a", "--password-env", "B", "x.pdf"])
        self.assertEqual(2, raised.exception.code)
        self.assertNotIn("not allowed with argument --password a", stderr.getvalue())

    def test_decimal_numbers_stay_json_strings(self):
        status, output, _ = self.run_cli([
            "--json", os.path.join(SAMPLES_DIR, "annotated-garden-notice.pdf"),
        ])
        self.assertEqual(0, status)
        rect = json.loads(output)["pages"][0]["annotations"][0]["rect"]
        self.assertIsInstance(rect[0], int)
        self.assertEqual("644.6397", rect[1])
        self.assertEqual(2, json.loads(output)["schema_version"])

    def test_library_logging_is_quiet_unless_verbose(self):
        path = os.path.join(SAMPLES_DIR, "library-annual-report.pdf")
        original = cli.build_report

        def noisy(*args, **kwargs):
            logging.getLogger("pdfreader.filters.flate").warning(
                "Skipping broken stream"
            )
            return original(*args, **kwargs)

        logger = logging.getLogger("pdfreader")
        before = (list(logger.handlers), logger.level, logger.propagate)
        with patch.object(cli, "build_report", noisy):
            status, _, error = self.run_cli(["--json", "-o", os.devnull, path])
            self.assertEqual((0, ""), (status, error))
            status, _, error = self.run_cli(
                ["-v", "--json", "-o", os.devnull, path]
            )
        self.assertEqual(0, status)
        self.assertEqual(
            "pdfreader: WARNING: Skipping broken stream\n", error
        )
        self.assertEqual(before, (list(logger.handlers), logger.level, logger.propagate))

    def test_broken_pipe_on_standard_output_is_quiet(self):
        class ClosedPipe(object):
            def write(self, text):
                raise BrokenPipeError(32, "Broken pipe")

            def flush(self):
                pass

        stderr = StringIO()
        with patch.object(sys, "stdout", ClosedPipe()), \
                patch.object(sys, "stderr", stderr):
            status = cli.main([
                os.path.join(SAMPLES_DIR, "library-annual-report.pdf"),
            ])
        self.assertEqual(cli.EXIT_BROKEN_PIPE, status)
        self.assertEqual("", stderr.getvalue())

    @unittest.skipIf(os.name == "nt", "POSIX pipe semantics")
    def test_real_closed_pipe_exits_quietly(self):
        environment = dict(os.environ)
        environment["PYTHONPATH"] = os.pathsep.join(
            [os.path.dirname(os.path.dirname(os.path.dirname(__file__)))]
            + ([environment["PYTHONPATH"]] if environment.get("PYTHONPATH") else [])
        )
        process = subprocess.Popen(
            [sys.executable, "-m", "pdfreader",
             os.path.join(SAMPLES_DIR, "library-annual-report.pdf")],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=environment,
        )
        process.stdout.close()
        error = process.stderr.read()
        process.stderr.close()
        status = process.wait()
        self.assertEqual(cli.EXIT_BROKEN_PIPE, status)
        self.assertEqual(b"", error)

    def _destination_pdf(self):
        repo = os.path.dirname(os.path.dirname(__file__))
        if repo not in sys.path:
            sys.path.insert(0, repo)
        try:
            from scripts.example_pdfs.writer import PDFBuilder
        except ImportError:
            self.skipTest("example PDF writer is not available")
        pdf = PDFBuilder()
        content = pdf.add_stream("", b"")
        page1 = pdf.reserve()
        page2 = pdf.reserve()
        pages = pdf.reserve()
        links = [
            "/Dest [%d 0 R /XYZ 10 20.5 null]" % page2,
            "/Dest (chapter.1)",
            "/A << /S /GoTo /D [%d 0 R /FitH 300] >>" % page2,
            "/A << /S /GoTo /D /Intro >>",
            "/A << /S /GoToR /F (other.pdf) /D [3 /Fit] >>",
            "/Dest << /D [%d 0 R /Fit] >>" % page2,
        ]
        annots = [
            pdf.add("<< /Type /Annot /Subtype /Link /Rect [0 0 10 10] %s >>" % link)
            for link in links
        ]
        pdf.set(page1, "<< /Type /Page /Parent %d 0 R /MediaBox [0 0 612 792] "
                       "/Contents %d 0 R /Annots [%s] >>"
                % (pages, content, " ".join("%d 0 R" % n for n in annots)))
        pdf.set(page2, "<< /Type /Page /Parent %d 0 R /MediaBox [0 0 612 792] "
                       "/Contents %d 0 R >>" % (pages, content))
        pdf.set(pages, "<< /Type /Pages /Kids [%d 0 R %d 0 R] /Count 2 >>"
                % (page1, page2))
        root = pdf.add("<< /Type /Catalog /Pages %d 0 R >>" % pages)
        return pdf.build(root=root), page2

    def test_self_referencing_destination_dictionary_is_bounded(self):
        # /A << /S /GoTo /D 6 0 R >> with 6 0 obj << /D 6 0 R >> used to
        # recurse until RecursionError and fail the whole report.
        cycle = {}
        cycle["D"] = cycle
        summary = cli._destination_summary(cycle)
        depth = 0
        while isinstance(summary, dict) and "D" in summary:
            summary = summary["D"]
            depth += 1
        self.assertLessEqual(depth, 6)

    def test_destinations_do_not_expand_page_objects(self):
        data, page2 = self._destination_pdf()
        status, output, error = self.run_cli(["--json", "--pages", "1", "-"],
                                             stdin=data)
        self.assertEqual(0, status, error)
        annotations = json.loads(output)["pages"][0]["annotations"]
        page_ref = {"type": "indirect_reference", "number": page2,
                    "generation": 0}
        self.assertEqual(
            [page_ref, "XYZ", 10, "20.5", None], annotations[0]["destination"]
        )
        self.assertEqual("chapter.1", annotations[1]["destination"])
        self.assertEqual(
            {"type": "GoTo", "destination": [page_ref, "FitH", 300]},
            annotations[2]["action"],
        )
        self.assertEqual("Intro", annotations[3]["action"]["destination"])
        self.assertEqual([3, "Fit"], annotations[4]["action"]["destination"])
        self.assertEqual({"D": [page_ref, "Fit"]}, annotations[5]["destination"])
        self.assertLess(len(output), 4000)

    def test_sample_destination_is_compact(self):
        status, output, error = self.run_cli([
            "--json", "--pages", "1",
            os.path.join(SAMPLES_DIR, "maple-hollow-registration-packet.pdf"),
        ])
        self.assertEqual(0, status, error)
        destinations = [
            annotation["destination"]
            for annotation in json.loads(output)["pages"][0]["annotations"]
            if "destination" in annotation
        ]
        self.assertEqual(1, len(destinations))
        self.assertEqual("indirect_reference", destinations[0][0]["type"])
        self.assertEqual("Fit", destinations[0][1])
        self.assertLess(len(json.dumps(destinations[0])), 200)


    def test_closed_standard_streams_in_process(self):
        sample = os.path.join(SAMPLES_DIR, "library-annual-report.pdf")
        stderr = StringIO()
        with patch.object(sys, "stdout", None), \
                patch.object(sys, "stderr", stderr):
            status = cli.main(["--json", sample])
        self.assertEqual(cli.EXIT_USAGE, status)
        self.assertEqual(
            "pdfreader: standard output is closed; use -o to write a file\n",
            stderr.getvalue(),
        )
        stdout = StringIO()
        with patch.object(sys, "stdout", stdout), \
                patch.object(sys, "stderr", None):
            status = cli.main(["/nonexistent-dir/missing.pdf"])
        self.assertEqual(cli.EXIT_USAGE, status)
        self.assertEqual("", stdout.getvalue())
        with patch.object(sys, "stdin", None), \
                patch.object(sys, "stderr", stderr):
            status = cli.main(["-"])
        self.assertEqual(cli.EXIT_USAGE, status)
        self.assertIn("standard input is closed", stderr.getvalue())

    def test_full_output_device_is_an_io_failure(self):
        class FullDevice(object):
            def write(self, text):
                raise OSError(28, "No space left on device")

            def flush(self):
                pass

        stderr = StringIO()
        with patch.object(sys, "stdout", FullDevice()), \
                patch.object(sys, "stderr", stderr):
            status = cli.main([
                os.path.join(SAMPLES_DIR, "library-annual-report.pdf"),
            ])
        self.assertEqual(cli.EXIT_USAGE, status)
        self.assertEqual(
            "pdfreader: writing standard output failed: "
            "No space left on device\n",
            stderr.getvalue(),
        )

    def test_output_in_missing_directory_is_a_usage_error(self):
        with tempfile.TemporaryDirectory() as directory:
            status, output, error = self.run_cli([
                "-o", os.path.join(directory, "missing", "report.txt"),
                os.path.join(SAMPLES_DIR, "library-annual-report.pdf"),
            ])
        self.assertEqual(cli.EXIT_USAGE, status)
        self.assertEqual("pdfreader: output directory does not exist\n", error)

    @unittest.skipIf(os.name == "nt", "POSIX descriptors")
    def test_real_closed_standard_output_and_error(self):
        sample = os.path.join(SAMPLES_DIR, "library-annual-report.pdf")
        environment = dict(os.environ)
        environment["PYTHONPATH"] = os.pathsep.join(
            [os.path.dirname(os.path.dirname(os.path.dirname(__file__)))]
            + ([environment["PYTHONPATH"]] if environment.get("PYTHONPATH") else [])
        )

        def run(command, close_stdout, close_stderr):
            def preexec():
                if close_stdout:
                    os.close(1)
                if close_stderr:
                    os.close(2)
            return subprocess.run(
                [sys.executable, "-m", "pdfreader"] + command,
                env=environment, stdin=subprocess.DEVNULL,
                stdout=None if close_stdout else subprocess.PIPE,
                stderr=None if close_stderr else subprocess.PIPE,
                preexec_fn=preexec,
            )

        result = run(["--json", sample], True, False)
        self.assertEqual(cli.EXIT_USAGE, result.returncode)
        self.assertEqual(
            b"pdfreader: standard output is closed; use -o to write a file\n",
            result.stderr,
        )
        result = run(["--json", sample], False, True)
        self.assertEqual(0, result.returncode)
        self.assertEqual("pdfreader.cli", json.loads(result.stdout)["schema"])
        result = run(["/nonexistent-dir/missing.pdf"], False, True)
        self.assertEqual(cli.EXIT_USAGE, result.returncode)
        self.assertEqual(b"", result.stdout)


if __name__ == "__main__":
    unittest.main()
