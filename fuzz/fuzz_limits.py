"""Atheris fuzz target: document parsing under tight safety limits.

Input layout: one selector byte choosing a ``SafetyLimits`` profile, then the
bytes of a PDF. Whatever the input, opening and walking the document must end
in a result or a ``PDFException`` (a limit that trips is a
``ParserLimitError``); the recovery report must stay bounded and consistent
with what was read. The seed corpus is the synthetic generator of
``pdfreader/_malformed.py``, so the limits are exercised from the first input.

``KeyError``, ``TypeError`` and ``IndexError`` are tolerated as in
``fuzz_document.py`` unless ``PDFREADER_STRICT_CONTRACT=1`` is set.
"""

import io
import logging
import os
import sys

import atheris

with atheris.instrument_imports(include=["pdfreader"]):
    from pdfreader import PDFDocument, PDFException, SafetyLimits
    from pdfreader.exceptions import ParserLimitError
    from pdfreader.safety import RecoveryReport

MAX_PAGES = 3
KNOWN_ESCAPES = (KeyError, TypeError, IndexError)
if os.environ.get("PDFREADER_STRICT_CONTRACT") == "1":
    KNOWN_ESCAPES = ()

PROFILES = (
    SafetyLimits(),
    SafetyLimits(max_objects=8),
    SafetyLimits(max_objects=64, max_xref_sections=2),
    SafetyLimits(max_xref_sections=1, max_nesting_depth=2),
    SafetyLimits(max_nesting_depth=5, recovery_work_factor=1),
    SafetyLimits(max_objects=None, max_xref_sections=None,
                 max_nesting_depth=1, recovery_work_factor=1),
)
LIMIT_NAMES = ("max_objects", "max_xref_sections")

logging.disable(logging.CRITICAL)


def check_report(report):
    assert len(report.events) <= RecoveryReport.MAX_EVENTS
    assert report.dropped >= 0 and report.objects_scanned >= 0
    assert report.as_dict()["events"] == [event.as_dict() for event in report]


def TestOneInput(data):
    if not data:
        return
    limits = PROFILES[data[0] % len(PROFILES)]
    pdf = data[1:]
    try:
        document = PDFDocument(io.BytesIO(pdf), limits=limits)
        try:
            for index, page in enumerate(document.pages()):
                if index >= MAX_PAGES:
                    break
                page.Resources
            check_report(document.recovery)
        finally:
            document.close()
    except ParserLimitError as error:
        assert error.context.get("resource") in LIMIT_NAMES
    except PDFException:
        pass
    except KNOWN_ESCAPES:
        pass


def main():
    atheris.Setup(sys.argv, TestOneInput)
    atheris.Fuzz()


if __name__ == "__main__":
    main()
