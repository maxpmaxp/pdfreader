#!/usr/bin/env python3
"""Changelog fragments: one small file per pull request instead of edits to
the shared lines of ``CHANGELOG.txt``.

Fragments live in ``changes/`` and are named ``<id>.<type>.rst`` where ``<id>``
is a pull request or issue number, or ``+<slug>`` for an entry without one, and
``<type>`` is one of ``fix``, ``feature``, ``performance``, ``docs``,
``breaking``, ``misc`` or ``skip``. See ``changes/README.rst``.

Usage::

    python scripts/changelog_fragments.py check [--base origin/master]
    python scripts/changelog_fragments.py compile --version X.Y.Z [--write]

Standard library only; works on Python 3.6 and newer.
"""
import argparse
import difflib
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CHANGES_DIR = "changes"
CHANGELOG = "CHANGELOG.txt"

# Fragment type -> CHANGELOG.txt subsection, in the order the subsections are
# written. "skip" is a marker meaning "this change needs no entry".
SECTIONS = (
    ("breaking", "Upgrade notes"),
    ("feature", "New features"),
    ("fix", "Fixes"),
    ("performance", "Performance"),
    ("docs", "Documentation"),
    ("misc", "Other changes"),
)
TYPES = tuple(t for t, _ in SECTIONS) + ("skip",)
NAME_RE = re.compile(
    r"^(?P<id>\d+|\+[A-Za-z0-9][A-Za-z0-9_-]*)\.(?P<type>[a-z]+)\.rst$")

# A pull request that changes any of these needs a fragment ...
TRACKED = ("pdfreader/", "scripts/", "benchmarks/", "doc/", "setup.py")
# ... unless it only changes test modules.
TEST_FILE_RE = re.compile(r"(^|/)test_[^/]*\.py$")


class FragmentError(Exception):
    pass


class Fragment(object):
    def __init__(self, path, ident, kind, text):
        self.path = path
        self.ident = ident
        self.kind = kind
        self.text = text

    def sort_key(self):
        # Numbered entries first in ascending order, then slugs.
        if self.ident.isdigit():
            return (0, int(self.ident), "")
        return (1, 0, self.ident)


def collect(root):
    """Return (fragments, errors) for every file in ``changes/``."""
    directory = os.path.join(root, CHANGES_DIR)
    fragments, errors = [], []
    if not os.path.isdir(directory):
        return fragments, ["{}/ does not exist".format(CHANGES_DIR)]
    for name in sorted(os.listdir(directory)):
        full = os.path.join(directory, name)
        if name == "README.rst" or name.startswith(".") or os.path.isdir(full):
            continue
        match = NAME_RE.match(name)
        if match is None:
            errors.append(
                "{}/{}: name must be <number>.<type>.rst or +<slug>.<type>.rst"
                .format(CHANGES_DIR, name))
            continue
        kind = match.group("type")
        if kind not in TYPES:
            errors.append("{}/{}: unknown type {!r}, expected one of {}".format(
                CHANGES_DIR, name, kind, ", ".join(TYPES)))
            continue
        with open(full, encoding="utf-8") as handle:
            text = handle.read().strip()
        if kind != "skip" and not text:
            errors.append("{}/{}: the entry text is empty".format(CHANGES_DIR, name))
            continue
        fragments.append(Fragment(full, match.group("id"), kind, text))
    return fragments, errors


def git(root, *args):
    try:
        proc = subprocess.run(
            ("git",) + args, cwd=root, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, universal_newlines=True)
    except OSError as exc:
        raise FragmentError("cannot run git: {}".format(exc))
    if proc.returncode != 0:
        raise FragmentError("git {} failed: {}".format(
            " ".join(args), proc.stderr.strip()))
    return proc.stdout


def needs_fragment(paths):
    """The tracked, non-test paths that require a fragment."""
    return [p for p in paths
            if (p == "setup.py" or p.startswith(TRACKED))
            and not TEST_FILE_RE.search(p)]


def check(root, base):
    fragments, errors = collect(root)
    diff = git(root, "diff", "--name-status", "--no-renames", base + "...HEAD")
    added, changed = [], []
    for line in diff.splitlines():
        status, _, path = line.partition("\t")
        changed.append(path)
        directory, _, name = path.rpartition("/")
        # An added fragment is the entry; a deleted one is the release pull
        # request that compiled the fragments into CHANGELOG.txt.
        if (status in ("A", "D") and directory == CHANGES_DIR
                and NAME_RE.match(name)):
            added.append(name)
    required = needs_fragment(changed)
    if required and not added:
        errors.append(
            "this change touches {} but adds no changelog fragment. Add "
            "{}/<number>.<type>.rst (types: {}), or {}/<number>.skip.rst if no "
            "entry is needed; see {}/README.rst".format(
                ", ".join(required[:3]) + (" and more" if len(required) > 3 else ""),
                CHANGES_DIR, ", ".join(TYPES), CHANGES_DIR, CHANGES_DIR))
    return errors, len(fragments)


def render_bullet(text):
    lines = text.splitlines()
    out = ["- " + lines[0].strip()]
    for line in lines[1:]:
        out.append("  " + line.rstrip() if line.strip() else "")
    return out


def render(fragments):
    """Map section title -> list of bullet lines."""
    by_title = {}
    for kind, title in SECTIONS:
        chosen = sorted((f for f in fragments if f.kind == kind),
                        key=Fragment.sort_key)
        if chosen:
            lines = []
            for fragment in chosen:
                lines.extend(render_bullet(fragment.text))
            by_title[title] = lines
    return by_title


HEADING_RE = re.compile(r"^pdfreader (\d+\.\d+\.\d+)(?:\.dev\d+)?(?: \(unreleased\))?$")


def is_underline(line, char):
    return bool(line) and set(line) == {char}


def first_section_bounds(lines):
    """(start, end) of the first ``pdfreader X`` section, end exclusive."""
    if not lines or not lines[0].startswith("pdfreader "):
        raise FragmentError("{} does not start with a 'pdfreader X.Y.Z' heading".format(CHANGELOG))
    end = len(lines)
    for i in range(1, len(lines) - 1):
        if lines[i].startswith("pdfreader ") and is_underline(lines[i + 1], "-"):
            end = i
            break
    return 0, end


def merge(lines, version, by_title):
    """Add the rendered subsections to the CHANGELOG lines for ``version``."""
    heading = "pdfreader " + version
    match = HEADING_RE.match(lines[0]) if lines else None
    if match is None or match.group(1) != version:
        # A new release section on top of the file.
        new = [heading, "-" * len(heading), ""]
        for _, title in SECTIONS:
            if title in by_title:
                new += [title, "~" * len(title), ""] + by_title[title] + [""]
        return new + lines
    lines = list(lines)
    lines[0:2] = [heading, "-" * len(heading)]
    _, end = first_section_bounds(lines)
    for _, title in SECTIONS:
        if title not in by_title:
            continue
        _, end = first_section_bounds(lines)
        titles = [i for i in range(1, end - 1)
                  if lines[i] == title and is_underline(lines[i + 1], "~")]
        if titles:
            start = titles[0] + 2
            stop = end
            for i in range(start, end - 1):
                if lines[i] and is_underline(lines[i + 1], "~"):
                    stop = i
                    break
            while stop > start and not lines[stop - 1].strip():
                stop -= 1
            lines[stop:stop] = by_title[title]
        else:
            stop = end
            while stop > 2 and not lines[stop - 1].strip():
                stop -= 1
            lines[stop:stop] = ["", title, "~" * len(title), ""] + by_title[title]
    return lines


def compile_fragments(root, version, write):
    if not re.match(r"^\d+\.\d+\.\d+$", version):
        raise FragmentError("--version must be a plain X.Y.Z version, got {!r}".format(version))
    fragments, errors = collect(root)
    if errors:
        raise FragmentError("\n".join(errors))
    path = os.path.join(root, CHANGELOG)
    with open(path, encoding="utf-8") as handle:
        old_text = handle.read()
    new_lines = merge(old_text.splitlines(), version, render(fragments))
    new_text = "\n".join(new_lines) + "\n"
    if write:
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(new_text)
        for fragment in fragments:
            os.remove(fragment.path)
    else:
        sys.stdout.writelines(difflib.unified_diff(
            old_text.splitlines(True), new_text.splitlines(True),
            CHANGELOG, CHANGELOG + " (compiled)"))
    return len(fragments)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--root", default=ROOT, help=argparse.SUPPRESS)
    sub = parser.add_subparsers(dest="command")
    sub.required = True
    p_check = sub.add_parser("check", help="validate fragments and require one for this change")
    p_check.add_argument("--base", default="origin/master",
                         help="branch to compare with (default: origin/master)")
    p_compile = sub.add_parser("compile", help="render fragments into CHANGELOG.txt")
    p_compile.add_argument("--version", required=True, help="release version, X.Y.Z")
    p_compile.add_argument("--write", action="store_true",
                           help="update CHANGELOG.txt and delete the fragments "
                                "(default: print a diff)")
    args = parser.parse_args(argv)
    try:
        if args.command == "check":
            errors, count = check(args.root, args.base)
            if errors:
                for error in errors:
                    print("changelog: " + error, file=sys.stderr)
                return 1
            print("changelog: ok ({} fragment(s) in {}/)".format(count, CHANGES_DIR))
            return 0
        count = compile_fragments(args.root, args.version, args.write)
        if args.write:
            print("changelog: compiled {} fragment(s) into {}".format(count, CHANGELOG))
        return 0
    except FragmentError as exc:
        print("changelog: " + str(exc), file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
