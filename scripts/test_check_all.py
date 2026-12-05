"""Tests for scripts/check_all.sh that do not run the real gates.

The script is run with a fake interpreter that succeeds, except when its
command line contains the text in ``FAKE_FAIL``, so the step bookkeeping
(PASS/FAIL/SKIP lines, "run every step", exit status) cannot rot.
"""
import os
import stat
import subprocess
import tempfile
import unittest

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "check_all.sh")
FAKE = """#!/bin/sh
case "$*" in
    *"$FAKE_FAIL"*) [ -n "$FAKE_FAIL" ] && { echo "fake failure: $*"; exit 1; } ;;
esac
exit 0
"""


@unittest.skipIf(os.name == "nt", "POSIX shell script")
class CheckAllTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.fake = os.path.join(cls.tmp.name, "fakepython")
        with open(cls.fake, "w") as handle:
            handle.write(FAKE)
        os.chmod(cls.fake, os.stat(cls.fake).st_mode | stat.S_IXUSR)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_script(self, *args, **env):
        environ = dict(os.environ, FAKE_FAIL=env.pop("fail", ""))
        # CI containers run as root in a checkout owned by another user, which
        # git refuses ("dubious ownership") unless the directory is trusted.
        environ.update(GIT_CONFIG_COUNT="1", GIT_CONFIG_KEY_0="safe.directory",
                       GIT_CONFIG_VALUE_0="*")
        proc = subprocess.run(
            ["sh", SCRIPT, "--python", self.fake] + list(args),
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            universal_newlines=True, env=environ)
        return proc.returncode, proc.stdout

    def test_all_steps_pass(self):
        code, out = self.run_script()
        self.assertEqual(code, 0, out)
        self.assertNotIn("FAIL", out)
        self.assertIn("check_all: OK", out)
        for name in ("public type stubs", "flake8", "unit tests with coverage",
                     "sphinx doctest", "sphinx html", "docs metadata",
                     "release version", "example PDFs", "changelog fragment"):
            self.assertRegex(out, r"(PASS|SKIP)  .*" + name)

    def test_failure_is_reported_and_other_steps_still_run(self):
        for marker, step in (
            ("check_stubs.py", "public type stubs"),
            ("flake8", "flake8"),
            ("coverage", "unit tests with coverage"),
            ("doctest", "sphinx doctest"),
            ("-W --keep-going", "sphinx html"),
            ("check_docs_metadata.py", "docs metadata"),
            ("check_release_version.py", "release version"),
            ("benchmarks.test_report", "benchmark harness tests"),
            ("check_example_pdfs.py", "example PDFs"),
            ("changelog_fragments.py", "changelog fragment"),
        ):
            with self.subTest(step=step):
                code, out = self.run_script(fail=marker)
                if step == "changelog fragment" and "SKIP  changelog" in out:
                    continue  # no usable git checkout (e.g. a CI container)
                self.assertEqual(code, 1, out)
                self.assertRegex(out, r"FAIL  .*" + step)
                self.assertIn("fake failure", out)
                self.assertIn("check_all: ", out)
                self.assertGreaterEqual(out.count("PASS  "), 5, out)
                self.assertNotIn("check_all: OK", out)

    def test_quick_skips_documentation_builds(self):
        code, out = self.run_script("--quick", fail="doctest")
        self.assertEqual(code, 0, out)
        self.assertEqual(out.count("SKIP  sphinx"), 2)
        self.assertIn("SKIP  docs metadata", out)

    def test_unusable_interpreter_fails_every_step(self):
        proc = subprocess.run(
            ["sh", SCRIPT, "--python", "/nonexistent/python", "--quick"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            universal_newlines=True)
        self.assertEqual(proc.returncode, 1, proc.stdout)
        self.assertNotIn("PASS  ", proc.stdout)

    def test_bad_arguments(self):
        for args in (["--bogus"], ["--python"]):
            proc = subprocess.run(
                ["sh", SCRIPT] + args, stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT, universal_newlines=True)
            self.assertEqual(proc.returncode, 2, proc.stdout)


if __name__ == "__main__":
    unittest.main()
