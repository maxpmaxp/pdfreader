=========================
Contributing to pdfreader
=========================

*pdfreader* is an open source project. You're welcome to contribute:

* Code patches
* Bug reports
* Patch reviews
* New features
* Documentation improvements

*pdfreader* uses GitHub `issues <https://github.com/maxpmaxp/pdfreader/issues>`_
to keep track of bugs and feature requests. It is a read-only PDF parser: creating,
editing, rasterizing or OCR-ing PDFs is out of scope (see ``ROADMAP.md``).

Development setup
=================

Python 3.6 or newer is supported (``python_requires`` in ``setup.py``); CI runs 3.6 through 3.14. From a clone::

    python -m venv .venv
    . .venv/bin/activate
    python -m pip install -e ".[test,docs,typing]"

The extras are ``test`` (coverage, flake8), ``docs`` (Sphinx) and ``typing`` (mypy,
used by the stub check).

Running the checks
==================

Run the same checks as CI locally
---------------------------------

One command runs every check that CI runs for a single Python version and exits
non-zero if any of them fails (it still runs all of them and prints one ``PASS``,
``FAIL`` or ``SKIP`` line per step)::

    python -m pip install -e ".[test,docs,typing]" -r requirements.txt
    scripts/check_all.sh

Options: ``--python PYTHON`` selects the interpreter (default ``python3``),
``--quick`` skips the documentation steps (doctest, HTML build, JSON-LD and
metadata checks), and ``--base REF`` sets the branch the changelog fragment check
compares with (default ``origin/master``; run ``git fetch origin`` first). It
covers the public stub check, the blocking flake8 set, the unit tests with
coverage, the benchmark harness tests, the Sphinx doctest and ``-W`` HTML builds
(each from a clean build directory), the docs metadata check, the release
version check, the example PDF check and the changelog fragment check, so it
takes a few minutes.

Individual checks
-----------------

Run these when you want one step only; CI runs the same commands.

Unit tests with branch coverage::

    python -m coverage run -m pdfreader.tests
    python -m coverage report

``python -m pdfreader.tests`` alone runs the suite without coverage. It finds the
tests relative to the installed package, so it works from any directory, and it
fails if it discovers none. The test modules and their fixtures (``benchmarks/``,
``scripts/``, ``doc/examples/pdfs``) are part of the source distribution (sdist) but
not of the wheel, so run the suite from a clone or an unpacked sdist, not from an
installed wheel.

The coverage floor is ``fail_under`` in ``pyproject.toml`` (currently 86; measured
coverage was 88.6% with coverage 7 on Python 3.10, branch coverage on). It is a
fixed minimum, not a ratchet: ``coverage report`` fails below it, and nothing
forces it upwards automatically. It sits a couple of points below the measurement
because older interpreters (CI also runs Python 3.6 with coverage 5.x) execute
version-specific compatibility branches and can report slightly lower. If you
raise it, re-measure on the oldest and newest supported Pythons first. New code
should still come with tests; do not lower the floor to make a change pass.

Public type stubs (``*.pyi``) and API examples::

    python scripts/check_stubs.py

Run it whenever you change the public API, and update the stubs together with the code.

flake8. The first command is blocking in CI; the rules it enforces are listed in
``.flake8`` (they are the ones the code base is currently clean for, so fix any
hit rather than ignoring it). The second command is advisory: it writes the full
report to a file and prints only a count per rule code and the files with the
most findings, which is also what the CI log shows::

    flake8 pdfreader benchmarks scripts fuzz setup.py doc/conf.py --count --show-source --statistics
    sh scripts/flake8_advisory.sh flake8-advisory.txt

To make another rule blocking, first make the code clean for it, then add it to
``select`` in ``.flake8``.

Benchmark harness tests, and a check that the generated example PDFs are
byte-identical to the checked-in ones (needs ``python -m pip install -r requirements.txt``)::

    python -m unittest benchmarks.test_benchmarks benchmarks.test_boundary_scans benchmarks.test_report
    python scripts/check_example_pdfs.py

Every bug fix needs a focused regression test.

Changelog fragments
-------------------

Pull requests do not edit ``CHANGELOG.txt``; each adds one small file to
``changes/`` instead, such as ``changes/123.fix.rst`` containing the entry text.
CI (the ``changelog`` job) fails a pull request that changes ``pdfreader/``,
``scripts/``, ``benchmarks/``, ``doc/`` or ``setup.py`` and adds no fragment; use
an empty ``<number>.skip.rst`` when no entry is needed. See ``changes/README.rst``
for the file names, the types and how fragments are compiled at release time::

    python scripts/changelog_fragments.py check

Fuzzing
=======

``fuzz/`` holds `Atheris <https://github.com/google/atheris>`_ fuzz targets for the
parser (``fuzz_document.py``), the parser under tight safety limits
(``fuzz_limits.py``) and the stream filters (``fuzz_filters.py``). They run
in CI with `ClusterFuzzLite <https://google.github.io/clusterfuzzlite/>`_ (a short
run on pull requests that touch the library, a longer weekly batch run). Malformed
input must raise only ``PDFException`` subclasses; the document target also
tolerates the built-in exceptions listed in ``pdfreader/test_mutation_contract.py``
unless ``PDFREADER_STRICT_CONTRACT=1`` is set. To run a target on Linux, with
``pip install atheris`` and pdfreader installed, from the repository root::

    mkdir -p /tmp/corpus && cp doc/examples/pdfs/*.pdf /tmp/corpus
    python fuzz/fuzz_document.py /tmp/corpus -dict=fuzz/pdf.dict -timeout=30 -max_total_time=60

A crash or timeout writes the offending input to the current directory; re-run the
target with that file as its only argument to reproduce it. ``fuzz/make_seeds.py OUT_DIR``
writes the seed corpora that CI uses.

The seed corpora include the synthetic malformed files of ``pdfreader/_malformed.py``,
a small deterministic generator (no randomness, no real documents) that the regression
tests, ``test_malformed_corpus.py`` and the safety-limit tests share. Add a case to
``cases()`` when you fix a malformed-input bug, rather than writing another builder
inside a test.

Dependency and GitHub Actions updates arrive as Dependabot pull requests
(``.github/dependabot.yml``); the same checks run on them as on any other pull request.

Building the documentation
==========================

From the repository root::

    python -m sphinx -W --keep-going -E -b html doc doc/_build/html
    python -m sphinx -E -b doctest doc doc/_build/doctest
    python -m sphinx -E -b linkcheck doc doc/_build/linkcheck

Check page titles and descriptions (one H1 per page, meta description of at most
160 characters, every ``llms.txt`` link resolves to a built page) after the HTML build::

    python scripts/check_docs_metadata.py doc/_build/html

The HTML build must be warning-free (``-W`` turns warnings into errors) and the
doctest build must report 0 failures; both are enforced in CI and on Read the Docs.
The link check is informational, because external sites can be down or rate-limit
CI runners; fix real broken links when you see them.

Writing documentation
=====================

* Make examples executable. Prefer ``.. doctest::`` blocks (with
  ``.. testsetup::`` / ``.. testcleanup::`` when needed) over plain code blocks, so
  that the doctest build proves the example still works.
* Use the sample PDFs in ``doc/examples/pdfs`` via the ``samples_dir`` variable that
  ``doc/conf.py`` injects into every doctest. Add a new sample only if no existing
  one demonstrates the behavior.
* Never add private or confidential PDFs, in docs, tests or fixtures. A sample must be
  small, minimal and redistributable, ideally generated or reduced by hand.
* Describe what the library does today. Do not promise reading-order reflow, table
  detection, OCR or PDF editing; pdfreader returns text in content-stream order.
* Keep API reference pages (``doc/api``) in sync with the code, and add new pages to a
  ``toctree``.

Reporting a bug
===============

Open an issue using the bug report template and include:

1. the pdfreader version (``python -c "import pdfreader; print(pdfreader.__version__)"``),
   Python version and OS;
2. a short, self-contained snippet that reproduces the problem;
3. the full traceback or the actual versus expected output;
4. a **minimal, non-confidential PDF**.

Issues are public. Do not attach documents containing personal, financial or other
confidential data. If your file is sensitive, reduce it to the smallest PDF that still
reproduces the problem: keep only the failing page (for example with a PDF page
extractor), replace real text with dummy text, and confirm that the error remains. If
that is not possible, describe the structure (producer, filters, fonts, encryption)
instead. For vulnerabilities, follow ``SECURITY.md`` rather than opening a public issue.

Pull requests
=============

* Keep each pull request focused: one fix, feature or maintenance change.
* Do not change the release version or ``CHANGELOG.txt`` in a regular pull request;
  maintainers do that in the release pull request (see ``RELEASING.md``). Add a
  changelog fragment in ``changes/`` instead (see above).
* Add tests and documentation for new behavior, and run the checks above.
