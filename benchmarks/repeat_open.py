#!/usr/bin/env python
"""Measure first-open parsing against explicit persistent-index reuse."""

import argparse
import hashlib
import io
import json
import os
import statistics
import sys
import tempfile
import time

try:
    from benchmarks.fixtures import fixture_bytes
except ImportError:
    from fixtures import fixture_bytes

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


from pdfreader import PDFDocument, PersistentIndex  # noqa: E402
from pdfreader.types.native import IndirectReference  # noqa: E402


CASES = {
    "form": ("maple-hollow-registration-packet.pdf", False),
    "xref-heavy": ("generated-xref-heavy.pdf", False),
    "deep-pages": ("generated-deep-page-tree.pdf", True),
    "tutorial": ("library-annual-report.pdf", True),
    "large-stream": ("generated-large-stream.pdf", False),
}


def _data(name):
    fixture, unused_pages = CASES[name]
    if fixture in (
        "generated-xref-heavy.pdf",
        "generated-deep-page-tree.pdf",
        "generated-large-stream.pdf",
    ):
        return fixture_bytes(fixture)
    path = os.path.join(PROJECT_ROOT, "doc", "examples", "pdfs", fixture)
    with open(path, "rb") as source:
        return source.read()


def _xref_lookup_facts(document, object_numbers):
    facts = []
    for number in object_numbers:
        obj = document.locate_object(number, 0)
        facts.append([number, type(obj).__name__, repr(obj)])
    return facts


def _source(data, path):
    """Return an in-memory stream, or open the file at ``path``."""
    return io.BytesIO(data) if path is None else path


def _open(data, index=None, enumerate_pages=False, object_numbers=(),
          path=None):
    started = time.perf_counter()
    document = PDFDocument(_source(data, path), index=index)
    pages = list(document.pages()) if enumerate_pages else []
    elapsed = time.perf_counter() - started
    facts = {
        "header_version": document.header.version,
        "page_count": len(pages),
        "page_markers": [
            str(getattr(page, "BenchmarkPage", None)) for page in pages
        ],
        "page_locations": [
            [source.num, source.gen]
            if isinstance(source, IndirectReference)
            else repr(source)
            for source in document._page_tree_index._page_sources
        ],
    }
    if object_numbers:
        facts["xref_lookups"] = _xref_lookup_facts(
            document, object_numbers
        )
    document.close()
    return elapsed, facts


def _semantic_digest(facts):
    encoded = json.dumps(
        facts,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def measure(name, repeat, verify="full", use_file=False):
    data = _data(name)
    enumerate_pages = CASES[name][1]
    object_numbers = (1, 10000, 20000) if name == "xref-heavy" else ()
    with tempfile.TemporaryDirectory() as directory:
        index_path = os.path.join(directory, "document.pdfreader-index")
        pdf_path = None
        if use_file:
            pdf_path = os.path.join(directory, "document.pdf")
            with open(pdf_path, "wb") as target:
                target.write(data)
        build_started = time.perf_counter()
        build_index = PersistentIndex(index_path, verify=verify)
        build_document = PDFDocument(
            _source(data, pdf_path), index=build_index
        )
        pages = list(build_document.pages()) if enumerate_pages else []
        build_seconds = time.perf_counter() - build_started
        expected = {
            "header_version": build_document.header.version,
            "page_count": len(pages),
            "page_markers": [
                str(getattr(page, "BenchmarkPage", None))
                for page in pages
            ],
            "page_locations": [
                [source.num, source.gen]
                if isinstance(source, IndirectReference)
                else repr(source)
                for source in build_document._page_tree_index._page_sources
            ],
        }
        if object_numbers:
            expected["xref_lookups"] = _xref_lookup_facts(
                build_document, object_numbers
            )
        index_save_started = time.perf_counter()
        build_document.save_index()
        index_save_seconds = time.perf_counter() - index_save_started

        first = []
        repeated = []
        for unused in range(repeat):
            elapsed, facts = _open(
                data,
                enumerate_pages=enumerate_pages,
                object_numbers=object_numbers,
                path=pdf_path,
            )
            if facts != expected:
                raise RuntimeError("ordinary-open semantics changed")
            first.append(elapsed)
            reader_index = PersistentIndex(index_path, verify=verify)
            elapsed, facts = _open(
                data,
                index=reader_index,
                enumerate_pages=enumerate_pages,
                object_numbers=object_numbers,
                path=pdf_path,
            )
            if facts != expected:
                raise RuntimeError("indexed-open semantics changed")
            if reader_index.last_load_status != "loaded":
                raise RuntimeError(
                    "indexed-open fell back to ordinary parsing"
                )
            repeated.append(elapsed)
        return {
            "fixture_size_bytes": len(data),
            "verify": verify,
            "source": "file" if use_file else "memory",
            "repeated_to_first_median_ratio": (
                statistics.median(repeated) / statistics.median(first)
            ),
            "first_open_median_seconds": statistics.median(first),
            "repeated_open_median_seconds": statistics.median(repeated),
            "first_open_samples_seconds": first,
            "repeated_open_samples_seconds": repeated,
            "index_build_seconds": build_seconds,
            "index_save_seconds": index_save_seconds,
            "semantic_sha256": _semantic_digest(expected),
        }


def _parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--case",
        action="append",
        choices=sorted(CASES),
        dest="cases",
        help="Case to run; repeat the option for multiple cases.",
    )
    parser.add_argument("--repeat", type=int, default=5)
    parser.add_argument(
        "--verify",
        choices=PersistentIndex.verify_modes,
        default="full",
        help="PersistentIndex verification mode (default: full).",
    )
    parser.add_argument(
        "--source",
        choices=("memory", "file"),
        default="memory",
        help="Open from an in-memory stream or a temporary file. The fast "
        "mode needs a file (it relies on the modification time).",
    )
    parser.add_argument("--output")
    args = parser.parse_args(argv)
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    return args


def main(argv=None):
    args = _parse_args(argv)
    result = {
        "repeat": args.repeat,
        "cases": {
            name: measure(
                name, args.repeat, args.verify, args.source == "file"
            )
            for name in (args.cases or sorted(CASES))
        },
    }
    encoded = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if args.output:
        with open(args.output, "w") as target:
            target.write(encoded)
    else:
        print(encoded, end="")


if __name__ == "__main__":
    main()
