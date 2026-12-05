"""Tests for scripts/changelog_fragments.py."""
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import changelog_fragments as cf  # noqa: E402

CHANGELOG = """\
pdfreader 0.3.1.dev0 (unreleased)
---------------------------------

Fixes
~~~~~

- first existing fix
- second existing fix
  continued

Performance
~~~~~~~~~~~

- existing speedup

pdfreader 0.3.0
---------------

Fixes
~~~~~

- old fix
"""


def write(path, text=""):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(text)


def run(*args):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cf.main(list(args))
    return code, out.getvalue(), err.getvalue()


class TempRepo(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = self._tmp.name

    def fragment(self, name, text="text"):
        write(os.path.join(self.root, "changes", name), text)

    def compile(self, *extra):
        return run("--root", self.root, "compile", "--version", "0.3.1", *extra)

    def changelog(self):
        with open(os.path.join(self.root, "CHANGELOG.txt"), encoding="utf-8") as handle:
            return handle.read()


class CollectTests(TempRepo):
    def test_valid_names(self):
        for name in ("12.fix.rst", "+slug-1_a.feature.rst", "7.skip.rst"):
            self.fragment(name, "" if "skip" in name else "x")
        self.fragment("README.rst", "docs")
        fragments, errors = cf.collect(self.root)
        self.assertEqual(errors, [])
        self.assertEqual(len(fragments), 3)

    def test_invalid_names_types_and_empty_text(self):
        self.fragment("fix.rst")
        self.fragment("12.bug.rst")
        self.fragment("13.fix.txt")
        self.fragment("14.fix.rst", "  \n")
        self.fragment("+.fix.rst")
        _, errors = cf.collect(self.root)
        self.assertEqual(len(errors), 5, errors)
        self.assertTrue(any("unknown type" in e for e in errors))
        self.assertTrue(any("empty" in e for e in errors))

    def test_missing_directory(self):
        _, errors = cf.collect(self.root)
        self.assertEqual(len(errors), 1)


class CompileTests(TempRepo):
    def setUp(self):
        super().setUp()
        write(os.path.join(self.root, "CHANGELOG.txt"), CHANGELOG)

    def test_appends_to_dev_section_and_removes_fragments(self):
        self.fragment("20.fix.rst", "new fix\nsecond line")
        self.fragment("3.fix.rst", "earlier fix")
        self.fragment("+zz.fix.rst", "slug fix")
        self.fragment("21.performance.rst", "faster")
        self.fragment("22.feature.rst", "a feature")
        self.fragment("23.breaking.rst", "act now")
        self.fragment("24.docs.rst", "docs")
        self.fragment("25.misc.rst", "misc")
        self.fragment("26.skip.rst", "")
        code, out, err = self.compile("--write")
        self.assertEqual(code, 0, err)
        text = self.changelog()
        self.assertEqual(text, """\
pdfreader 0.3.1
---------------

Fixes
~~~~~

- first existing fix
- second existing fix
  continued
- earlier fix
- new fix
  second line
- slug fix

Performance
~~~~~~~~~~~

- existing speedup
- faster

Upgrade notes
~~~~~~~~~~~~~

- act now

New features
~~~~~~~~~~~~

- a feature

Documentation
~~~~~~~~~~~~~

- docs

Other changes
~~~~~~~~~~~~~

- misc

pdfreader 0.3.0
---------------

Fixes
~~~~~

- old fix
""")
        self.assertEqual(os.listdir(os.path.join(self.root, "changes")), [])

    def test_dry_run_prints_diff_and_changes_nothing(self):
        self.fragment("20.fix.rst", "new fix")
        code, out, err = self.compile()
        self.assertEqual(code, 0, err)
        self.assertIn("+- new fix", out)
        self.assertEqual(self.changelog(), CHANGELOG)
        self.assertTrue(os.path.exists(os.path.join(self.root, "changes", "20.fix.rst")))

    def test_new_section_when_version_differs(self):
        self.fragment("1.fix.rst", "fix")
        code, _, err = run("--root", self.root, "compile", "--version", "0.4.0", "--write")
        self.assertEqual(code, 0, err)
        self.assertTrue(self.changelog().startswith(
            "pdfreader 0.4.0\n---------------\n\nFixes\n~~~~~\n\n- fix\n\n"
            "pdfreader 0.3.1.dev0 (unreleased)\n"))

    def test_invalid_fragment_or_version_changes_nothing(self):
        self.fragment("1.fix.rst", "")
        code, _, err = self.compile("--write")
        self.assertEqual(code, 1)
        self.assertIn("empty", err)
        self.assertEqual(self.changelog(), CHANGELOG)
        code, _, err = run("--root", self.root, "compile", "--version", "0.3.1.dev0")
        self.assertEqual(code, 1)

    def test_result_is_stable_under_check_release_version_heading(self):
        self.fragment("1.fix.rst", "fix")
        self.compile("--write")
        self.assertEqual(self.changelog().splitlines()[0], "pdfreader 0.3.1")


def git(root, *args):
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid",
         "-c", "commit.gpgsign=false"] + list(args),
        cwd=root, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


class CheckTests(TempRepo):
    def setUp(self):
        super().setUp()
        git(self.root, "init", "-q")
        git(self.root, "checkout", "-q", "-b", "master")
        write(os.path.join(self.root, "pdfreader", "a.py"), "x = 1\n")
        write(os.path.join(self.root, "changes", "README.rst"), "docs\n")
        write(os.path.join(self.root, "README.rst"), "docs\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "base")
        git(self.root, "checkout", "-q", "-b", "feature")

    def commit(self, *files):
        for name, text in files:
            write(os.path.join(self.root, name), text)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "change")

    def check(self):
        return run("--root", self.root, "check", "--base", "master")

    def test_no_changes_passes(self):
        code, out, _ = self.check()
        self.assertEqual(code, 0)
        self.assertIn("ok", out)

    def test_library_change_without_fragment_fails(self):
        for path in ("pdfreader/a.py", "scripts/x.py", "benchmarks/x.py",
                     "doc/x.rst", "setup.py"):
            with self.subTest(path=path):
                git(self.root, "checkout", "-q", "-B", "feature", "master")
                self.commit((path, "y = 2\n"))
                code, _, err = self.check()
                self.assertEqual(code, 1)
                self.assertIn("adds no changelog fragment", err)

    def test_fragment_or_skip_satisfies_the_check(self):
        for name, text in (("5.fix.rst", "fixed"), ("5.skip.rst", ""),
                           ("+tooling.skip.rst", "")):
            with self.subTest(name=name):
                git(self.root, "checkout", "-q", "-B", "feature", "master")
                self.commit(("pdfreader/a.py", "x = 2\n"), ("changes/" + name, text))
                code, _, err = self.check()
                self.assertEqual(code, 0, err)

    def test_invalid_fragment_fails_even_with_other_changes(self):
        self.commit(("pdfreader/a.py", "x = 2\n"), ("changes/5.fix.rst", ""))
        code, _, err = self.check()
        self.assertEqual(code, 1)
        self.assertIn("empty", err)

    def test_modified_existing_fragment_does_not_count(self):
        git(self.root, "checkout", "-q", "master")
        write(os.path.join(self.root, "changes", "9.fix.rst"), "old\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "fragment on master")
        git(self.root, "checkout", "-q", "-B", "feature", "master")
        self.commit(("pdfreader/a.py", "x = 2\n"), ("changes/9.fix.rst", "edited\n"))
        code, _, _ = self.check()
        self.assertEqual(code, 1)

    def test_release_pull_request_deleting_fragments_passes(self):
        git(self.root, "checkout", "-q", "master")
        write(os.path.join(self.root, "changes", "9.fix.rst"), "old\n")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "fragment on master")
        git(self.root, "checkout", "-q", "-B", "feature", "master")
        git(self.root, "rm", "-q", "changes/9.fix.rst")
        self.commit(("setup.py", "version = 1\n"))
        code, _, err = self.check()
        self.assertEqual(code, 0, err)

    def test_test_only_and_prose_changes_need_no_fragment(self):
        self.commit(("pdfreader/test_a.py", "pass\n"), ("README.rst", "more\n"),
                    ("CHANGELOG.txt", "x\n"))
        code, _, err = self.check()
        self.assertEqual(code, 0, err)

    def test_unknown_base_is_an_error(self):
        code, _, err = run("--root", self.root, "check", "--base", "nope")
        self.assertEqual(code, 1)
        self.assertIn("git diff", err)


if __name__ == "__main__":
    unittest.main()
