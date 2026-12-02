#!/usr/bin/env python3
import pathlib
import re
import sys


ROOT = pathlib.Path(__file__).resolve().parents[1]
VERSION_PATTERN = r"\d+\.\d+\.\d+"


def extract(path, pattern, label):
    text = (ROOT / path).read_text(encoding="utf-8")
    match = re.search(pattern, text, re.MULTILINE)
    if match is None:
        raise ValueError("Could not find {} in {}".format(label, path))
    return match.group(1)


def main():
    versions = {
        "setup.py": extract(
            "setup.py",
            r"^version = ['\"](" + VERSION_PATTERN + r")['\"]\s*$",
            "version",
        ),
        "pdfreader/__init__.py": extract(
            "pdfreader/__init__.py",
            r"^__version__ = version = ['\"](" + VERSION_PATTERN + r")['\"]\s*$",
            "runtime version",
        ),
        "CHANGELOG.txt": extract(
            "CHANGELOG.txt", r"\Apdfreader (" + VERSION_PATTERN + r")$", "release heading"
        ),
        "doc/installation.rst": extract(
            "doc/installation.rst",
            r'^\s*python -m pip install "pdfreader==('
            + VERSION_PATTERN
            + r')"\s*$',
            "installation pin",
        ),
    }

    expected = sys.argv[1] if len(sys.argv) > 1 else versions["setup.py"]
    if re.fullmatch(VERSION_PATTERN, expected) is None:
        raise ValueError("Release versions must use the X.Y.Z format: {!r}".format(expected))

    mismatches = [
        "{}={!r}".format(path, version)
        for path, version in sorted(versions.items())
        if version != expected
    ]
    if mismatches:
        raise ValueError(
            "Release version {!r} is inconsistent: {}".format(
                expected, ", ".join(mismatches)
            )
        )

    conf_text = (ROOT / "doc/conf.py").read_text(encoding="utf-8")
    if "version = pdfreader.version" not in conf_text:
        raise ValueError("doc/conf.py must derive version from pdfreader.version")
    if "release = pdfreader.version" not in conf_text:
        raise ValueError("doc/conf.py must derive release from pdfreader.version")

    print("Release version {} is consistent".format(expected))


if __name__ == "__main__":
    main()
