#!/usr/bin/env python3
"""Check the built HTML documentation for search/AI discoverability basics.

For every content page: exactly one page H1 and a ``<meta name="description">``
of at most 160 characters. Every link in ``doc/_extra/llms.txt`` that points at
the published site must resolve to a built page.

Usage (after ``python -m sphinx -b html doc doc/_build/html``)::

    python scripts/check_docs_metadata.py [BUILD_DIR]
"""
import html.parser
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SITE = "https://pdfreader.readthedocs.io/en/latest/"
MAX_DESCRIPTION = 160
GENERATED_PAGES = {"genindex.html", "search.html", "py-modindex.html"}


class PageParser(html.parser.HTMLParser):
    def __init__(self):
        super().__init__()
        self.h1 = 0
        self.description = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "h1" and "logo" not in (attrs.get("class") or "").split():
            self.h1 += 1
        elif tag == "meta" and attrs.get("name") == "description":
            self.description = attrs.get("content")


def check_pages(build_dir):
    errors = []
    pages = sorted(
        p for p in build_dir.rglob("*.html")
        if p.name not in GENERATED_PAGES and "_sources" not in p.parts
        and "_static" not in p.parts
    )
    if not pages:
        errors.append("no HTML pages under {}".format(build_dir))
    for page in pages:
        parser = PageParser()
        parser.feed(page.read_text(encoding="utf-8"))
        name = page.relative_to(build_dir).as_posix()
        if parser.h1 != 1:
            errors.append("{}: expected one H1, found {}".format(name, parser.h1))
        if not parser.description:
            errors.append("{}: missing meta description".format(name))
        elif len(parser.description) > MAX_DESCRIPTION:
            errors.append("{}: meta description is {} characters (max {})".format(
                name, len(parser.description), MAX_DESCRIPTION))
    return errors, len(pages)


def check_llms(build_dir):
    errors = []
    text = (ROOT / "doc" / "_extra" / "llms.txt").read_text(encoding="utf-8")
    for url in re.findall(r"\]\((https?://[^)\s]+)\)", text):
        if not url.startswith(SITE):
            continue
        relative = url[len(SITE):].split("#")[0] or "index.html"
        if not (build_dir / relative).is_file():
            errors.append("llms.txt: {} has no built page".format(url))
    return errors


def main(argv):
    build_dir = pathlib.Path(argv[1] if len(argv) > 1 else ROOT / "doc" / "_build" / "html")
    errors, count = check_pages(build_dir)
    errors += check_llms(build_dir)
    for error in errors:
        print(error)
    if errors:
        return 1
    print("Documentation metadata ok on {} pages".format(count))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
