import struct
import unittest
from unittest.mock import patch

from .exceptions import (
    EncryptionException, ExtractionException, FilterException,
    InvalidEncryptionObjectError, InvalidFilterError, InvalidPasswordError,
    NavigationException,
    ParseException, ParserException, PDFException, ResourceException,
    EOFException, PersistentIndexError, UnsupportedEncryptionError,
    UnsupportedFilterError,
)
from .filters import apply_filter
from .types.native import apply_filter_multi
from .securityhandler import StandardSecurityHandlerV4, security_handler_factory
from .types.native import IndirectObject, String
from .types.native import HexString, Name, Stream
from .types.content import Operator
from .types.filestructure import PDFTrailer
from .types.xref import XRef
from .document import PDFDocument
from .viewer.pdfviewer import PageDoesNotExist
from .viewer.resources import Resources
from .viewer.simple import TextOperatorsMixin
from .codecs.glyphs import GlyphInfo, UnknownGlyphError


class _Page(object):
    Resources = None
    Parent = None


class ExceptionHierarchyTests(unittest.TestCase):

    def test_parser_and_eof_errors_have_a_common_parse_base(self):
        parser_error = ParserException(
            "bad syntax",
            object_ref=(12, 0),
            recovery_action="repair the PDF",
        )
        eof_error = EOFException("truncated", recovery_action="check the file")

        self.assertIsInstance(parser_error, PDFException)
        self.assertIsInstance(parser_error, ParseException)
        self.assertIsInstance(eof_error, PDFException)
        self.assertIsInstance(eof_error, ParseException)
        self.assertNotIsInstance(eof_error, ParserException)
        self.assertEqual(parser_error.object_ref, (12, 0))
        self.assertEqual(parser_error.context["object_ref"], (12, 0))

    def test_unsupported_filter_keeps_legacy_not_implemented_catch(self):
        with self.assertRaises(UnsupportedFilterError) as raised:
            apply_filter("UnknownFilter", b"stream bytes")

        error = raised.exception
        self.assertIsInstance(error, FilterException)
        self.assertIsInstance(error, PDFException)
        self.assertIsInstance(error, NotImplementedError)
        self.assertEqual(error.filter, "UnknownFilter")
        self.assertEqual(error.context["filter"], "UnknownFilter")
        self.assertNotIn("stream bytes", str(error))

    def test_filter_error_chains_decoder_failure_without_stream_data(self):
        with patch("pdfreader.filters.crypt.decode", side_effect=NotImplementedError("Crypt")):
            with self.assertRaises(UnsupportedFilterError) as raised:
                apply_filter("Crypt", b"secret stream bytes")

        self.assertIsInstance(raised.exception.__cause__, NotImplementedError)
        self.assertNotIn("secret stream bytes", str(raised.exception))

    def test_filter_decoder_failures_have_a_common_safe_type(self):
        for name, params in (
            ("DCTDecode", None),
            ("CCITTFaxDecode", {"K": 0, "Columns": 1}),
        ):
            with self.subTest(filter=name):
                with self.assertRaises(FilterException) as raised:
                    apply_filter(name, b"not a valid stream", params)
                self.assertEqual(raised.exception.filter, name)
                self.assertNotIn("not a valid stream", str(raised.exception))
                self.assertIsInstance(raised.exception, ValueError)

    def test_xref_filter_failures_keep_their_focused_type(self):
        stream = Stream(
            {
                "Length": 1,
                "Size": 1,
                "W": [1, 1, 1],
                "Filter": Name("UnknownFilter"),
            },
            b"X",
        )

        with self.assertRaises(UnsupportedFilterError) as raised:
            XRef.from_stream(stream)

        self.assertIsInstance(raised.exception, FilterException)
        self.assertNotIsInstance(raised.exception, ParseException)

    def test_invalid_filter_definition_preserves_type_error_compatibility(self):
        with self.assertRaises(InvalidFilterError) as raised:
            apply_filter_multi(42, b"stream", None)

        self.assertIsInstance(raised.exception, FilterException)
        self.assertIsInstance(raised.exception, TypeError)

        with self.assertRaises(InvalidFilterError) as malformed:
            apply_filter_multi([["FlateDecode"]], b"stream", None)
        self.assertIsInstance(malformed.exception.__cause__, TypeError)

        for invalid_name in (42, b"PasswordBytes"):
            with self.subTest(invalid_name=invalid_name):
                with self.assertRaises(InvalidFilterError) as raised:
                    apply_filter(invalid_name, b"stream")
                self.assertEqual(raised.exception.filter, type(invalid_name).__name__)
                self.assertNotIn("PasswordBytes", str(raised.exception))

    def test_encryption_failures_are_focused_and_safe(self):
        with self.assertRaises(UnsupportedEncryptionError) as raised:
            security_handler_factory([], {"V": 99})

        error = raised.exception
        self.assertIsInstance(error, EncryptionException)
        self.assertIsInstance(error, ValueError)
        self.assertIn("version 99", str(error))
        self.assertIn("recovery_action", error.context)

        password_error = InvalidPasswordError(
            "The PDF password is incorrect.",
            recovery_action="check the password",
        )
        self.assertIsInstance(password_error, EncryptionException)
        self.assertNotIn("secret", str(password_error))

        with self.assertRaises(EncryptionException) as malformed:
            security_handler_factory(["00"], {"V": 2})
        self.assertIsInstance(malformed.exception.__cause__, KeyError)
        self.assertNotIn("00", str(malformed.exception))

    def test_encryption_dictionary_without_crypt_filters_is_reported(self):
        # V 4 without /CF (found by mutation fuzzing) used to leak a bare
        # AttributeError once only the password type was checked separately.
        with self.assertRaises(EncryptionException) as missing_cf:
            security_handler_factory(
                ["00"],
                {"V": 4, "R": 4, "P": -1, "O": b"0" * 32, "U": b"0" * 32,
                 "StmF": "StdCF", "StrF": "StdCF"},
            )
        self.assertIsInstance(missing_cf.exception, EncryptionException)
        self.assertIn("recovery_action", missing_cf.exception.context)

    def test_document_rejects_malformed_encryption_and_root_objects(self):
        class _Parser(object):
            header = object()

            def __init__(self, trailer):
                self.trailer = trailer

        malformed_encryption = _Parser(
            PDFTrailer([], Root=object(), Encrypt=5)
        )
        with patch(
            "pdfreader.document.RegistryPDFParser",
            return_value=malformed_encryption,
        ):
            with self.assertRaises(InvalidEncryptionObjectError):
                PDFDocument(object())

        missing_root = _Parser(PDFTrailer([], Root=None))
        with patch(
            "pdfreader.document.RegistryPDFParser",
            return_value=missing_root,
        ):
            with self.assertRaises(ParseException):
                PDFDocument(object())

        with self.assertRaises(EncryptionException) as oversized:
            security_handler_factory(
                ["00"],
                {"V": 2, "R": 2, "P": 2 ** 40, "O": "00", "U": "00"},
            )
        self.assertIsInstance(oversized.exception.__cause__, struct.error)

    def test_invalid_encryption_object_has_safe_reference_context(self):
        error = InvalidEncryptionObjectError(
            "Cannot decrypt the referenced PDF object.",
            object_ref=IndirectObject(4, 0, None),
        )

        self.assertIsInstance(error, EncryptionException)
        self.assertIsInstance(error, TypeError)
        self.assertEqual(error.object_ref, (4, 0))

        handler = StandardSecurityHandlerV4.__new__(StandardSecurityHandlerV4)
        handler.key = b"0" * 16
        handler.strf = "StdCF"
        handler.stmf = "StdCF"
        handler.encrypt_metadata = True
        handler.cfm = {"StdCF": handler.decrypt_aes128}
        with self.assertRaises(InvalidEncryptionObjectError) as malformed:
            handler.decrypt(IndirectObject(5, 0, Name("NotEncryptable")))
        self.assertIsNone(malformed.exception.__cause__)

        # a string without an AES IV is empty data, not a failure (see test_encryption_interop)
        self.assertEqual(handler.decrypt(IndirectObject(5, 0, String(b""))), b"")

        def failing_decryptor(*args):
            raise ValueError("bad data")

        handler.cfm = {"StdCF": failing_decryptor}
        with self.assertRaises(InvalidEncryptionObjectError) as malformed:
            handler.decrypt(IndirectObject(5, 0, String(b"data")))
        self.assertIsInstance(malformed.exception.__cause__, ValueError)

    def test_page_navigation_preserves_value_error_compatibility(self):
        error = PageDoesNotExist(7)

        self.assertIsInstance(error, NavigationException)
        self.assertIsInstance(error, PDFException)
        self.assertIsInstance(error, ValueError)
        self.assertEqual(error.page, 7)
        self.assertEqual(error.context["page"], 7)
        self.assertEqual(error.args, (7,))
        self.assertIn("Page 7", str(error))

        legacy = PageDoesNotExist()
        self.assertEqual(legacy.args, ())
        self.assertIsNone(legacy.page)

    def test_malformed_font_resource_has_a_chained_resource_error(self):
        viewer = TextOperatorsMixin.__new__(TextOperatorsMixin)
        viewer._active_actual_text = lambda: None
        viewer._diagnostic_page_number = 2
        viewer.current_page_number = 2
        viewer.gss = type("GraphicsState", (), {"state": type("State", (), {
            "font_name": "F1",
        })()})()
        viewer.resources = type("Resources", (), {"Font": {"F1": 1}})()
        viewer._decoder_cache = type("DecoderCache", (), {
            "handles_unmapped": False,
        })()

        with self.assertRaises(ResourceException) as raised:
            viewer.decode_string(b"text", operator="Tj")
        self.assertIsInstance(raised.exception.__cause__, AttributeError)

    def test_invalid_resources_raise_a_chained_focused_error(self):
        page = _Page()
        page.Resources = {"Font": "not a dictionary"}

        with self.assertRaises(ResourceException) as raised:
            Resources.from_page(page)

        error = raised.exception
        self.assertIsInstance(error, PDFException)
        self.assertEqual(error.resource, "Font")
        self.assertIn("recovery_action", error.context)

        page.Resources = {"ProcSet": [1]}
        with self.assertRaises(ResourceException) as malformed:
            Resources.from_page(page)
        self.assertIsInstance(malformed.exception.__cause__, TypeError)

        page.Resources = {"UnknownExtension": 1}
        resources = Resources.from_page(page)
        self.assertEqual(resources.Font, {})

    def test_unknown_glyph_is_an_extraction_error_with_context(self):
        glyph = GlyphInfo(
            "font-key",
            b"\x02",
            resource_name="F1",
            page_number=3,
        )
        error = UnknownGlyphError(glyph, operator="Tj")

        self.assertIsInstance(error, ExtractionException)
        self.assertIsInstance(error, PDFException)
        self.assertIsInstance(error, UnicodeError)
        self.assertEqual(error.context["page"], 3)
        self.assertEqual(error.context["operator"], "Tj")
        self.assertEqual(error.context["resource"], "F1")
        self.assertIn("02", str(error))

    def test_malformed_actual_text_is_an_extraction_error(self):
        viewer = TextOperatorsMixin.__new__(TextOperatorsMixin)
        viewer._decoder_cache = type("DecoderCache", (), {
            "custom_glyph_handling": True,
        })()
        viewer._diagnostic_page_number = 4
        viewer.current_page_number = 4
        viewer._marked_content_stack = []

        with self.assertRaises(ExtractionException) as raised:
            viewer.on_BDC(
                Operator("BDC", ["Span", {"ActualText": HexString("0")}])
            )

        self.assertIsInstance(raised.exception.__cause__, ValueError)


class BufferReadErrorTests(unittest.TestCase):
    """Reading past the input is a PDFException and still a TypeError."""

    def assert_malformed(self, data):
        from io import BytesIO
        from pdfreader import BufferReadError, PDFDocument, PDFException

        with self.assertRaises(PDFException) as raised:
            PDFDocument(BytesIO(data))
        self.assertIsInstance(raised.exception, TypeError)
        self.assertIsInstance(raised.exception, BufferReadError)
        self.assertTrue(raised.exception.recovery_action)

    def test_empty_input(self):
        self.assert_malformed(b"")

    def test_non_pdf_input(self):
        self.assert_malformed(b"notapdf\n")

    def test_header_only_input(self):
        self.assert_malformed(b"%PDF-1.4\n")


class InputErrorClassTests(unittest.TestCase):
    """Input failures use the PDFException hierarchy, usage errors do not."""

    def test_new_classes_keep_their_builtin_bases(self):
        from . import (
            ImageConversionError, IndexFormatError, PersistentIndexError,
        )

        self.assertTrue(issubclass(PersistentIndexError, PDFException))
        self.assertTrue(issubclass(PersistentIndexError, ValueError))
        self.assertTrue(issubclass(IndexFormatError, PersistentIndexError))
        self.assertTrue(issubclass(ImageConversionError, ExtractionException))
        self.assertTrue(issubclass(ImageConversionError, ValueError))

    def test_eof_exception_is_a_value_error_but_not_a_parser_exception(self):
        self.assertTrue(issubclass(EOFException, ValueError))
        self.assertTrue(issubclass(EOFException, PDFException))
        self.assertFalse(issubclass(EOFException, ParserException))

    def test_index_state_errors_are_pdf_exceptions(self):
        import os
        import tempfile
        from io import BytesIO
        from . import PDFDocument, PersistentIndex
        from .index import _fingerprint

        samples = os.path.join(
            os.path.dirname(os.path.dirname(__file__)),
            "doc", "examples", "pdfs",
        )
        with open(os.path.join(samples, "library-annual-report.pdf"),
                  "rb") as source:
            data = source.read()
        with tempfile.TemporaryDirectory() as directory:
            index = PersistentIndex(os.path.join(directory, "x.idx"))
            document = PDFDocument(BytesIO(data), index=index)
            # An index limit is an input problem, not a programming error.
            index.max_index_bytes = 10
            with self.assertRaises(PersistentIndexError) as raised:
                document.save_index()
            self.assertIsInstance(raised.exception, ValueError)
            self.assertIsInstance(raised.exception, PDFException)

            # Using an index with a document opened without it is a usage
            # error and stays a plain ValueError.
            other = PDFDocument(BytesIO(data))
            with self.assertRaises(ValueError) as raised:
                PersistentIndex(os.path.join(directory, "y.idx")).save(other)
            self.assertNotIsInstance(raised.exception, PDFException)

            with self.assertRaises(PersistentIndexError):
                _fingerprint(object())

    def test_malformed_index_values_raise_index_format_error(self):
        from . import IndexFormatError
        from .index import _decode_value

        with self.assertRaises(IndexFormatError) as raised:
            _decode_value(["bogus"])
        self.assertIsInstance(raised.exception, ValueError)

    def test_streaming_usage_errors_stay_builtin(self):
        from .streaming import ExtractionCategories

        with self.assertRaises(ValueError) as raised:
            ExtractionCategories.normalize("nope")
        self.assertNotIsInstance(raised.exception, PDFException)

    def test_unsupported_icc_component_count_is_a_conversion_error(self):
        from . import ImageConversionError
        from .pillow import PILImageMixin
        from .types.native import Array

        class Profile(object):
            N = 2

        with self.assertRaises(ImageConversionError) as raised:
            PILImageMixin.get_pil_colorspace(Array(["ICCBased", Profile()]))
        self.assertIsInstance(raised.exception, ExtractionException)
        self.assertIsInstance(raised.exception, ValueError)


if __name__ == "__main__":
    unittest.main()
