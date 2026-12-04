#!/usr/bin/env python3
import pathlib
import re
import sys


ROOT = pathlib.Path(__file__).resolve().parents[1]
VERSION_PATTERN = r"\d+\.\d+\.\d+"
# The working tree may carry an unreleased development version (X.Y.Z.devN).
DEV_VERSION_PATTERN = VERSION_PATTERN + r"(?:\.dev\d+)?"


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
            r"^version = ['\"](" + DEV_VERSION_PATTERN + r")['\"]\s*$",
            "version",
        ),
        "pdfreader/__init__.py": extract(
            "pdfreader/__init__.py",
            r"^__version__ = version = ['\"](" + DEV_VERSION_PATTERN + r")['\"]\s*$",
            "runtime version",
        ),
        "CHANGELOG.txt": extract(
            "CHANGELOG.txt",
            r"\Apdfreader (" + DEV_VERSION_PATTERN + r")(?: \(unreleased\))?$",
            "release heading",
        ),
        "doc/installation.rst": extract(
            "doc/installation.rst",
            r'^\s*python -m pip install "pdfreader==('
            + VERSION_PATTERN
            + r')"\s*$',
            "installation pin",
        ),
    }

    if len(sys.argv) > 1:
        # An explicit version (the release tag) must be a final release and
        # every location, including the installation pin, must match it.
        expected = sys.argv[1]
        if re.fullmatch(VERSION_PATTERN, expected) is None:
            raise ValueError(
                "Release versions must use the X.Y.Z format: {!r}".format(expected)
            )
        checked = versions
    else:
        expected = versions["setup.py"]
        checked = versions
        if re.fullmatch(VERSION_PATTERN, expected) is None:
            # Development tree: the install pin names the latest published
            # release, which must be older than the development version.
            base = tuple(int(part) for part in expected.split(".")[:3])
            pin = tuple(
                int(part) for part in versions["doc/installation.rst"].split(".")
            )
            if pin >= base:
                raise ValueError(
                    "Installation pin {} must be an earlier release than {}".format(
                        versions["doc/installation.rst"], expected
                    )
                )
            checked = {
                path: version
                for path, version in versions.items()
                if path != "doc/installation.rst"
            }

    mismatches = [
        "{}={!r}".format(path, version)
        for path, version in sorted(checked.items())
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

    print("Version {} is consistent".format(expected))


if __name__ == "__main__":
    main()
