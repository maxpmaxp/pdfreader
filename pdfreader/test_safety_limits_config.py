"""SafetyLimits: configuration, limit errors, and the recovery report."""
import io
import json
import logging
import unittest
from contextlib import contextmanager

from . import PDFDocument, SafetyLimits, SimplePDFViewer
from . import _malformed
from .exceptions import ParserException, ParserLimitError, PDFException
from .parsers import base
from .safety import RecoveryReport, normalize_safety_limits


@contextmanager
def quiet():
    logging.disable(logging.CRITICAL)
    try:
        yield
    finally:
        logging.disable(logging.NOTSET)


def open_document(data, **limits):
    return PDFDocument(io.BytesIO(data), limits=SafetyLimits(**limits))


class SafetyLimitsTests(unittest.TestCase):

    def test_defaults_are_generous_and_documented(self):
        limits = SafetyLimits()
        self.assertEqual(5000000, limits.max_objects)
        self.assertEqual(10000, limits.max_xref_sections)
        self.assertEqual(base.MAX_NESTING_DEPTH, limits.max_nesting_depth)
        self.assertEqual(4, limits.recovery_work_factor)
        self.assertEqual(SafetyLimits(), normalize_safety_limits(None))
        self.assertIn("max_objects=5000000", repr(limits))

    def test_values_are_validated(self):
        for name in SafetyLimits.names:
            for bad in (0, -1, True, 1.5, "10"):
                with self.subTest(name=name, value=bad):
                    with self.assertRaises(ValueError):
                        SafetyLimits(**{name: bad})
        SafetyLimits(max_objects=None, max_xref_sections=None)
        for name in ("max_nesting_depth", "recovery_work_factor"):
            with self.assertRaises(ValueError):
                SafetyLimits(**{name: None})

    def test_equality(self):
        self.assertEqual(SafetyLimits(max_objects=7), SafetyLimits(max_objects=7))
        self.assertNotEqual(SafetyLimits(max_objects=7), SafetyLimits())
        self.assertNotEqual(SafetyLimits(), object())

    def test_limits_argument_is_type_checked(self):
        data = _malformed.build_pdf()
        for bad in (5, {"max_objects": 1}, "limits"):
            with self.assertRaises(TypeError):
                PDFDocument(io.BytesIO(data), limits=bad)

    def test_document_and_viewer_expose_the_limits(self):
        data = _malformed.build_pdf()
        limits = SafetyLimits(max_objects=10)
        self.assertIs(limits, PDFDocument(io.BytesIO(data), limits=limits).limits)
        viewer = SimplePDFViewer(io.BytesIO(data), limits=limits)
        self.assertIs(limits, viewer.doc.limits)
        self.assertEqual(SafetyLimits(), PDFDocument(io.BytesIO(data)).limits)


class MaxObjectsTests(unittest.TestCase):

    def test_recovery_scan_stops_at_the_limit(self):
        data = _malformed.many_objects(300)
        with quiet():
            for limit in (3, 100, 304):
                with self.subTest(limit=limit):
                    with self.assertRaises(ParserLimitError) as caught:
                        open_document(data, max_objects=limit)
                    error = caught.exception
                    self.assertEqual("max_objects", error.context["resource"])
                    self.assertIn("max_objects", error.recovery_action)
                    self.assertIsInstance(error, ParserException)
                    self.assertIsInstance(error, PDFException)
            self.assertEqual(1, len(list(open_document(data, max_objects=305).pages())))
            self.assertEqual(1, len(list(open_document(data, max_objects=None).pages())))

    def test_damaged_startxref_is_recovered_within_a_sufficient_limit(self):
        data = _malformed.build_pdf(startxref=3)
        with quiet():
            self.assertEqual(1, len(list(open_document(data, max_objects=5).pages())))
            with self.assertRaises(ParserLimitError):
                open_document(data, max_objects=4)

    def test_brute_force_lookup_stops_at_the_limit(self):
        # object 6 is not in the cross-reference table: a lookup scans for it
        objects = _malformed.default_objects()
        objects[6] = b"(found by a scan)"
        data = _malformed.build_pdf(objects, unlisted=(6,))
        with quiet():
            document = open_document(data)
            self.assertEqual(b"found by a scan", bytes(document.locate_object(6, 0)))
            self.assertGreaterEqual(document.recovery.objects_scanned, 1)
            self.assertEqual(["object_scan"], [e.kind for e in document.recovery])
            document = open_document(data, max_objects=1)
            # the scan starts at the top of the file: object 1 is the first one
            with self.assertRaises(ParserLimitError):
                document.locate_object(6, 0)

    def test_a_retry_after_the_limit_fails_again(self):
        objects = _malformed.default_objects()
        objects[6] = b"(first)"
        objects[7] = b"(second)"
        data = _malformed.build_pdf(objects, unlisted=(6, 7))
        with quiet():
            document = open_document(data, max_objects=1)
            for _ in range(3):
                with self.assertRaises(ParserLimitError):
                    document.locate_object(7, 0)

    def test_objects_parked_for_a_later_length_count_against_the_limit(self):
        objects = _malformed.default_objects()
        for number in range(6, 26):
            objects[number] = b"<< /Length 40 0 R >>\nstream\nabc\nendstream"
        objects[40] = b"3"
        data = _malformed.build_pdf(objects, unlisted=tuple(range(6, 26)) + (40,))
        with quiet():
            with self.assertRaises(ParserLimitError):
                open_document(data, max_objects=10).locate_object(40, 0)
            self.assertEqual(3, open_document(data).locate_object(40, 0))

    def test_limit_error_is_not_swallowed_as_a_missing_object(self):
        data = _malformed.many_objects(50)
        with quiet():
            with self.assertRaises(ParserLimitError):
                SimplePDFViewer(io.BytesIO(data), limits=SafetyLimits(max_objects=10))


class MaxXrefSectionsTests(unittest.TestCase):

    def test_long_prev_chain_is_rejected(self):
        data = _malformed.incremental_updates(30)  # 31 sections
        with quiet():
            for limit in (1, 10, 30):
                with self.subTest(limit=limit):
                    with self.assertRaises(ParserLimitError) as caught:
                        open_document(data, max_xref_sections=limit)
                    self.assertEqual("max_xref_sections", caught.exception.context["resource"])
            self.assertEqual(1, len(list(open_document(data, max_xref_sections=31).pages())))
            self.assertEqual(1, len(list(open_document(data, max_xref_sections=None).pages())))

    def test_chain_error_is_not_turned_into_a_recovery_scan(self):
        data = _malformed.incremental_updates(5)
        with quiet():
            with self.assertRaises(ParserLimitError):
                open_document(data, max_xref_sections=2)

    def test_a_loop_is_still_a_cyclic_chain_error(self):
        with quiet():
            with self.assertRaisesRegex(ParserException, "Cyclic"):
                open_document(_malformed._prev_loop(), max_xref_sections=None)


class MaxNestingDepthTests(unittest.TestCase):

    def test_document_limit_applies_to_its_objects(self):
        data = _malformed.nested_page(b"[", b"]", 30)
        with quiet():
            self.assertEqual(1, len(list(open_document(data).pages())))
            document = open_document(data, max_nesting_depth=10)
            self.assertEqual([], list(document.pages()))  # the page object is unreadable

    def test_default_depth_is_the_module_default(self):
        parser = base.BasicTypesParser(b"[[[1]]]")
        self.assertEqual(base.MAX_NESTING_DEPTH, parser._depth_limit)

    def test_deep_value_is_rejected_by_a_lowered_parser_limit(self):
        parser = base.BasicTypesParser(b"[" * 8 + b"1" + b"]" * 8)
        parser._depth_limit = 5
        with self.assertRaisesRegex(ParserException, "more than 5 levels"):
            parser.object()

    def test_document_limit_applies_to_objects_in_object_streams(self):
        value = _malformed.nested(b"[", b"]", 8)
        index = b"6 0 "
        payload = index + value
        objects = _malformed.default_objects()
        objects[7] = _malformed.stream_object(
            payload, b"/Type /ObjStm /N 1 /First " + str(len(index)).encode("ascii"))
        data = _malformed.build_pdf(objects, xref=False)
        with quiet():
            document = open_document(data, max_nesting_depth=100)
            self.assertEqual(1, len(document.locate_object(6, 0)))
            document = open_document(data, max_nesting_depth=4)
            self.assertIsNone(document.locate_object(6, 0))  # too deep: reads as null


class RecoveryWorkTests(unittest.TestCase):

    def damaged_streams(self, count):
        # streams that never end: each one makes the scan look ahead for an
        # `endobj` that does not come
        data = _malformed.build_pdf(xref=False)
        for number in range(6, 6 + count):
            data += (str(number).encode() + b" 0 obj\n<< /Length 999999 >>\nstream\n"
                     + b"A" * 300 + b"\n")
        return data

    def test_budget_exhaustion_is_reported_and_bounded(self):
        data = self.damaged_streams(200)
        with quiet():
            document = open_document(data, recovery_work_factor=1)
        kinds = [event.kind for event in document.recovery]
        self.assertIn("recovery_work_exhausted", kinds)
        self.assertEqual(1, kinds.count("recovery_work_exhausted"))
        self.assertEqual(1, len(list(document.pages())))

    def test_ample_budget_is_not_exhausted(self):
        data = self.damaged_streams(2)
        with quiet():
            document = open_document(data)
        self.assertEqual(["xref_rebuilt"], [event.kind for event in document.recovery])


class RecoveryReportTests(unittest.TestCase):

    def test_clean_file_has_an_empty_report(self):
        for data in (_malformed.build_pdf(), _malformed.incremental_updates(3)):
            document = open_document(data)
            list(document.pages())
            report = document.recovery
            self.assertFalse(report)
            self.assertFalse(report.recovered)
            self.assertEqual([], report.events)
            self.assertEqual(0, len(report))
            self.assertEqual(0, report.objects_scanned)

    def test_rebuilt_xref_is_reported_as_data(self):
        for name, data in (
            ("no xref", _malformed.build_pdf(xref=False)),
            ("bad startxref", _malformed.build_pdf(startxref=3)),
            ("out of range", _malformed.build_pdf(startxref=10 ** 12)),
        ):
            with self.subTest(name):
                with quiet():
                    report = open_document(data).recovery
                self.assertTrue(report)
                self.assertTrue(report.recovered)
                self.assertEqual(["xref_rebuilt"], [e.kind for e in report])
                event = report.events[0]
                self.assertEqual(5, event.objects)
                self.assertEqual(5, report.objects_scanned)
                self.assertGreater(event.bytes_scanned, 0)
                self.assertTrue(event.reason)

    def test_report_is_json_compatible_and_contains_no_file_content(self):
        with quiet():
            report = open_document(_malformed.build_pdf(startxref=3)).recovery
        text = json.dumps(report.as_dict(), sort_keys=True)
        data = json.loads(text)
        self.assertEqual(
            ["bytes_scanned", "dropped", "events", "objects_scanned", "recovered"],
            sorted(data))
        self.assertEqual(
            ["bytes_scanned", "kind", "object_ref", "objects", "offset", "reason"],
            sorted(data["events"][0]))
        self.assertNotIn("Synthetic sample page", text)
        self.assertIn("RecoveryReport", repr(report))
        self.assertIn("xref_rebuilt", repr(report.events[0]))

    def test_missing_object_is_reported_once_per_object(self):
        data = _malformed.build_pdf()
        with quiet():
            document = open_document(data)
            document.locate_object(77, 0)
            document.locate_object(78, 0)
        refs = [e.object_ref for e in document.recovery if e.kind == "object_missing"]
        self.assertIn((77, 0), refs)
        self.assertEqual(len(refs), len(set(refs)))

    def test_events_are_capped(self):
        report = RecoveryReport()
        for number in range(RecoveryReport.MAX_EVENTS + 25):
            report.record("object_missing", object_ref=(number, 0))
        self.assertEqual(RecoveryReport.MAX_EVENTS, len(report.events))
        self.assertEqual(25, report.dropped)
        self.assertTrue(report)
        self.assertEqual(25, report.as_dict()["dropped"])
        # scan events are capped as well, and counting never raises
        full = RecoveryReport()
        for number in range(RecoveryReport.MAX_EVENTS):
            full.record("object_missing", object_ref=(number, 0))
        full.scanned(3)
        self.assertEqual(1, full.dropped)
        self.assertEqual(3, full.objects_scanned)

    def test_rebuild_state_survives_the_event_cap(self):
        report = RecoveryReport()
        for number in range(RecoveryReport.MAX_EVENTS):
            report.record("object_missing", object_ref=(number, 0))
        report.record("xref_rebuilt", reason="x")
        self.assertTrue(report.recovered)
        self.assertTrue(report.as_dict()["recovered"])

    def test_scan_events_are_aggregated(self):
        report = RecoveryReport()
        for number in range(1, 40):
            report.scanned(1, offset=number, object_ref=(number, 0))
        self.assertEqual(1, len(report.events))
        self.assertEqual(39, report.events[0].objects)
        self.assertEqual(39, report.objects_scanned)
        self.assertEqual(1, report.events[0].offset)


class SignatureScanTests(unittest.TestCase):

    def test_a_reached_limit_is_not_hidden_as_an_unsigned_document(self):
        objects = _malformed.default_objects()
        objects[1] = b"<< /Type /Catalog /Pages 2 0 R /AcroForm 7 0 R >>"
        objects[7] = b"<< /Fields [8 0 R] >>"
        objects[8] = (b"<< /FT /Sig /T (Sign1) /V 9 0 R >>")
        objects[9] = b"<< /Type /Sig /Filter /Adobe.PPKLite /Name (Fictional Signer) >>"
        data = _malformed.build_pdf(objects, xref=False)
        with quiet():
            self.assertEqual(1, len(open_document(data).signatures))
            document = open_document(data, max_objects=100)
            document.parser.limits = SafetyLimits(max_objects=100)
            # a lookup that has to scan again with a limit already spent
            document.parser._bf_object_count = 100
            document.registry.clear_cache()
            document._resolved_objects.clear()
            document.parser.xref_index.clear()
            document.parser.registry.indirect_object_offsets.clear()
            document.parser.brute_force_state = document.parser.get_state()
            document.parser.reset(document.header.offset)
            document.parser.brute_force_state = document.parser.get_state()
            with self.assertRaises(ParserLimitError):
                document.signatures


if __name__ == "__main__":
    unittest.main()
