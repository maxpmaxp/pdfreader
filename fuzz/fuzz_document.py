"""Atheris fuzz target: parse, walk and render arbitrary bytes as a PDF.

Malformed input must raise only the documented ``PDFException`` hierarchy.
Any other exception (``RecursionError``, ``MemoryError``, ``ValueError``,
...) is a crash, and a hang is reported by the fuzzer's per-input timeout.

``KeyError``, ``TypeError`` and ``IndexError`` are known gaps of that contract
that still escape from low-level code (the same three are tolerated by
``pdfreader/test_mutation_contract.py``). They are tolerated here too, so the
first one does not stop the run and hide new findings. Set
``PDFREADER_STRICT_CONTRACT=1``, as for the test suite, to treat them as
crashes.
"""

import io
import logging
import os
import sys

import atheris

with atheris.instrument_imports(include=["pdfreader"]):
    from pdfreader import PDFDocument, PDFException, SimplePDFViewer

MAX_PAGES = 3
KNOWN_ESCAPES = (KeyError, TypeError, IndexError)
if os.environ.get("PDFREADER_STRICT_CONTRACT") == "1":
    KNOWN_ESCAPES = ()

logging.disable(logging.CRITICAL)


def TestOneInput(data):
    try:
        document = PDFDocument(io.BytesIO(data))
        try:
            for index, page in enumerate(document.pages()):
                if index >= MAX_PAGES:
                    break
                # Resolve the page's resources dictionary.
                page.Resources
            # List the attachments and decode a few of them under a small limit.
            for item in document.attachments[:MAX_PAGES]:
                if item.has_embedded_data:
                    try:
                        item.check(max_bytes=1024 * 1024)
                    except PDFException:
                        pass
            document.portfolio
        finally:
            document.close()

        with SimplePDFViewer(io.BytesIO(data)) as viewer:
            for index, _ in enumerate(viewer.iter_pages()):
                if index >= MAX_PAGES:
                    break
                viewer.render()
    except PDFException:
        pass
    except KNOWN_ESCAPES:
        pass


def main():
    atheris.Setup(sys.argv, TestOneInput)
    atheris.Fuzz()


if __name__ == "__main__":
    main()
