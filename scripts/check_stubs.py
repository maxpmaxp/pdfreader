#!/usr/bin/env python
"""Validate the checked-in PEP 561 stubs and representative API examples."""

from __future__ import print_function

import argparse
import ast
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import zipfile


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STUBS = (
    "pdfreader/__init__.pyi",
    "pdfreader/attachments.pyi",
    "pdfreader/cache.pyi",
    "pdfreader/document.pyi",
    "pdfreader/streaming.pyi",
    "pdfreader/exceptions.pyi",
    "pdfreader/forms.pyi",
    "pdfreader/index.pyi",
    "pdfreader/pillow.pyi",
    "pdfreader/safety.pyi",
    "pdfreader/signatures.pyi",
    "pdfreader/codecs/__init__.pyi",
    "pdfreader/codecs/glyphs.pyi",
    "pdfreader/types/__init__.pyi",
    "pdfreader/types/cmap.pyi",
    "pdfreader/types/content.pyi",
    "pdfreader/types/filestructure.pyi",
    "pdfreader/types/native.pyi",
    "pdfreader/types/objects.pyi",
    "pdfreader/types/xref.pyi",
    "pdfreader/viewer/__init__.pyi",
    "pdfreader/viewer/canvas.pyi",
    "pdfreader/viewer/graphicsstate.pyi",
    "pdfreader/viewer/pdfviewer.pyi",
    "pdfreader/viewer/resources.pyi",
    "pdfreader/viewer/simple.pyi",
)
EXPECTED_PACKAGE_FILES = STUBS + ("pdfreader/py.typed",)
STUBTEST_ALLOWLIST = "scripts/stubtest-allowlist.txt"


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


def mypy_version():
    """Return the installed mypy version as a tuple of ints, or None."""
    try:
        output = subprocess.check_output(
            [sys.executable, "-m", "mypy", "--version"],
            stderr=subprocess.STDOUT,
        ).decode("utf-8", "replace")
    except (OSError, subprocess.CalledProcessError):
        return None
    match = re.search(r"mypy (\d+)\.(\d+)", output)
    return (int(match.group(1)), int(match.group(2))) if match else None


def validate_with_mypy():
    command = [
        sys.executable,
        "-m",
        "mypy",
        "--follow-imports=skip",
        "--ignore-missing-imports",
        "--no-error-summary",
    ]
    version = mypy_version()
    if version is not None and version[0] >= 2:
        # mypy 2.x dropped the old --python-version targets (3.9 is
        # rejected); check against the running interpreter instead. The
        # supported range for CI and release builds is mypy>=1.13,<2.
        pass
    elif sys.version_info < (3, 8):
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


def validate_with_stubtest():
    """Compare the stubs with the runtime modules using mypy.stubtest.

    The stubs are copied into a scratch directory and passed through
    MYPYPATH so that the unstubbed ``.py`` modules are not type-checked.
    Every accepted difference lives, with a reason, in
    ``scripts/stubtest-allowlist.txt``. Skipped on interpreters or mypy
    versions that stubtest does not support well.
    """
    version = mypy_version()
    if sys.version_info < (3, 9) or version is None or version < (1, 13):
        print("Skipping mypy.stubtest: needs Python 3.9+ and mypy>=1.13.")
        return
    allowlist = os.path.join(ROOT, STUBTEST_ALLOWLIST)
    if not os.path.isfile(allowlist):
        raise AssertionError("missing {}".format(STUBTEST_ALLOWLIST))
    scratch = tempfile.mkdtemp(prefix="pdfreader-stubtest-")
    try:
        for relative_path in STUBS:
            target = os.path.join(scratch, relative_path)
            os.makedirs(os.path.dirname(target), exist_ok=True)
            shutil.copyfile(os.path.join(ROOT, relative_path), target)
        environment = dict(os.environ)
        environment["MYPYPATH"] = scratch
        environment["PYTHONPATH"] = os.pathsep.join(
            [ROOT] + ([environment["PYTHONPATH"]]
                      if environment.get("PYTHONPATH") else [])
        )
        # --ignore-unused-allowlist: some entries only apply on some Python
        # versions.
        subprocess.check_call(
            [
                sys.executable, "-m", "mypy.stubtest", "pdfreader",
                "--allowlist", allowlist, "--ignore-unused-allowlist",
            ],
            cwd=scratch,
            env=environment,
        )
    finally:
        shutil.rmtree(scratch, ignore_errors=True)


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
    parser.add_argument(
        "--skip-stubtest", action="store_true",
        help="skip the mypy.stubtest comparison against the runtime",
    )
    args = parser.parse_args(argv)

    validate_source_files()
    validate_with_mypy()
    if not args.skip_stubtest:
        validate_with_stubtest()
    validate_archives(args.dist)
    print("Stub syntax, public API typing, and package contents are valid.")


if __name__ == "__main__":
    main()
