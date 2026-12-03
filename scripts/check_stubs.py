#!/usr/bin/env python
"""Validate the checked-in PEP 561 stubs and representative API examples."""

from __future__ import print_function

import argparse
import ast
import os
import subprocess
import sys
import tarfile
import zipfile


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STUBS = (
    "pdfreader/__init__.pyi",
    "pdfreader/cache.pyi",
    "pdfreader/document.pyi",
    "pdfreader/streaming.pyi",
    "pdfreader/exceptions.pyi",
    "pdfreader/index.pyi",
    "pdfreader/codecs/__init__.pyi",
    "pdfreader/codecs/glyphs.pyi",
    "pdfreader/viewer/__init__.pyi",
    "pdfreader/viewer/canvas.pyi",
    "pdfreader/viewer/graphicsstate.pyi",
    "pdfreader/viewer/pdfviewer.pyi",
    "pdfreader/viewer/resources.pyi",
    "pdfreader/viewer/simple.pyi",
)
EXPECTED_PACKAGE_FILES = STUBS + ("pdfreader/py.typed",)


def parse_python_36(path):
    with open(path, "rb") as source_file:
        source = source_file.read()
    try:
        ast.parse(source, filename=path, feature_version=(3, 6))
    except TypeError:
        # Python 3.6 and 3.7 do not expose ast.parse(feature_version=...).
        ast.parse(source, filename=path)


def validate_source_files():
    for relative_path in STUBS + ("scripts/check_stubs.py", "tests/typing/public_api.py"):
        path = os.path.join(ROOT, relative_path)
        if not os.path.isfile(path):
            raise AssertionError("missing typing validation file: {}".format(relative_path))
        parse_python_36(path)

    marker = os.path.join(ROOT, "pdfreader", "py.typed")
    if not os.path.isfile(marker):
        raise AssertionError("missing PEP 561 marker: pdfreader/py.typed")


def validate_with_mypy():
    command = [
        sys.executable,
        "-m",
        "mypy",
        "--follow-imports=skip",
        "--ignore-missing-imports",
        "--no-error-summary",
    ]
    if sys.version_info < (3, 8):
        command.extend(("--python-version", "3.6"))
    elif sys.version_info < (3, 9):
        command.extend(("--python-version", "3.8"))
    else:
        command.extend(("--python-version", "3.9"))
    command.append(os.path.join(ROOT, "tests", "typing", "public_api.py"))
    try:
        subprocess.check_call(command, cwd=ROOT)
    except OSError as error:
        raise RuntimeError(
            "mypy is required for stub validation; install the typing extra"
        ) from error


def archive_names(path):
    if path.endswith(".whl"):
        with zipfile.ZipFile(path) as archive:
            return set(archive.namelist())
    if path.endswith((".tar.gz", ".tgz", ".tar")):
        with tarfile.open(path, "r:*") as archive:
            return set(archive.getnames())
    raise ValueError("unsupported distribution archive: {}".format(path))


def validate_archives(paths):
    for path in paths:
        names = archive_names(path)
        missing = [
            expected
            for expected in EXPECTED_PACKAGE_FILES
            if not any(name.endswith(expected) for name in names)
        ]
        if missing:
            raise AssertionError(
                "{} is missing packaged typing files: {}".format(
                    path, ", ".join(missing)
                )
            )


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("--dist", nargs="*", default=[])
    args = parser.parse_args(argv)

    validate_source_files()
    validate_with_mypy()
    validate_archives(args.dist)
    print("Stub syntax, public API typing, and package contents are valid.")


if __name__ == "__main__":
    main()
