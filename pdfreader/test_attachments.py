"""Embedded files and portfolios (``PDFDocument.attachments`` and ``PDFDocument.portfolio``).

The files are written here from scratch and are fictional. The tests check what the
reader reports as stored and that the bytes are decoded only on request and under a limit.
"""
import datetime
import functools
import hashlib
import io
import logging
import os
import unittest
import zlib
from unittest import mock

from . import (
    Attachment, AttachmentCheck, AttachmentError, AttachmentLimitError, AttachmentList,
    AttachmentSource, CollectionEntry, CollectionField, PDFDocument, Portfolio,
)
from . import attachments
from .exceptions import NavigationException, ParserLimitError, PDFException
from .filters import limits
from .test_encryption_r6 import (
    FILE_ID, encrypt_data, encrypt_dictionary_text, make_encryption_values, prepare,
)
from .test_forms import assemble

SAMPLE = os.path.join(
    os.path.dirname(os.path.dirname(__file__)),
    "doc", "examples", "pdfs", "harbour-newsletter-attachments.pdf",
)

PAYLOAD = b"Plot 7: tomatoes, beans.\n"


def md5_hex(data):
    return hashlib.md5(data).hexdigest()


def stream_object(entries, body):
    return ("<< %s /Length %d >>\nstream\n" % (entries, len(body))).encode("ascii") + \
        body + b"\nendstream"


def embedded(data=PAYLOAD, params="", entries="", compress=True):
    """An embedded file stream object body with ``/Params`` filled in by the caller."""
    body = zlib.compress(data) if compress else data
    flt = "/Filter /FlateDecode " if compress else ""
    return stream_object("/Type /EmbeddedFile %s%s/Params << %s >>" % (entries, flt, params), body)


def spec(name="note.txt", stream=5, extra=""):
    """A file specification dictionary body."""
    return ("<< /Type /Filespec /F (%s) /UF (%s) /EF << /F %d 0 R >> %s >>"
            % (name, name, stream, extra)).encode("ascii")


def catalog(extra=b"", names=b"", annots=b""):
    return {
        1: b"<< /Type /Catalog /Pages 2 0 R %s %s >>" % (names, extra),
        2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] %s >>" % annots,
    }


def tree(entries):
    """A catalog ``/Names`` entry whose embedded files tree is the flat ``/Names`` list."""
    return b"/Names << /EmbeddedFiles << /Names [%s] >> >>" % entries


def build(objects, **kwargs):
    return assemble(objects, **kwargs)


def open_bytes(data, **kwargs):
    return PDFDocument(io.BytesIO(data), **kwargs)


def attachments_of(objects, **kwargs):
    return open_bytes(build(objects, **kwargs)).attachments


def simple_file(data=PAYLOAD, params="", entries="", extra="", compress=True, name="note.txt"):
    objects = catalog(names=tree(b"(%s) 4 0 R" % name.encode("ascii")))
    objects[4] = spec(name, 5, extra)
    objects[5] = embedded(data, params, entries, compress)
    return objects


def quiet(test):
    """Runs a test that reads damaged objects without the parser's error logging."""
    @functools.wraps(test)
    def wrapper(self):
        logging.disable(logging.CRITICAL)
        try:
            return test(self)
        finally:
            logging.disable(logging.NOTSET)
    return wrapper


def only(objects):
    found = attachments_of(objects)
    assert len(found) == 1, found
    return found[0]


class MetadataTests(unittest.TestCase):

    def test_every_field_of_a_complete_file_specification(self):
        params = "/Size %d /CheckSum <%s> /CreationDate (D:20240102030405Z) /ModDate (D:20240203000000+01'00')" % (
            len(PAYLOAD), md5_hex(PAYLOAD))
        objects = catalog(names=tree(b"(plots) 4 0 R"))
        objects[4] = (b"<< /Type /Filespec /FS /URL /F (note.txt) /UF <FEFF006E006F00740065002000E9> "
                      b"/DOS (NOTE.TXT) /Mac (note mac) /Unix (note.unix) /Desc (Plot list) "
                      b"/AFRelationship /Data /EF << /F 5 0 R >> >>")
        objects[5] = embedded(params=params, entries="/Subtype /text#2Fplain ")
        item = only(objects)
        self.assertIsInstance(item, Attachment)
        self.assertEqual(item.name, "note é")
        self.assertEqual(item.unicode_name, "note é")
        self.assertEqual(item.file_name, "note.txt")
        self.assertEqual((item.dos_name, item.mac_name, item.unix_name), ("NOTE.TXT", "note mac", "note.unix"))
        self.assertEqual(item.tree_name, "plots")
        self.assertEqual(item.description, "Plot list")
        self.assertEqual(item.mime_type, "text/plain")
        self.assertEqual(item.declared_size, len(PAYLOAD))
        self.assertEqual(item.checksum, hashlib.md5(PAYLOAD).digest())
        self.assertEqual(item.created, datetime.datetime(2024, 1, 2, 3, 4, 5, tzinfo=item.created.tzinfo))
        self.assertEqual(item.created.utcoffset(), datetime.timedelta(0))
        self.assertEqual(item.modified.utcoffset(), datetime.timedelta(hours=1))
        self.assertEqual(item.created_raw, "D:20240102030405Z")
        self.assertEqual(item.relationship, "Data")
        self.assertEqual(item.file_system, "URL")
        self.assertTrue(item.has_embedded_data)
        self.assertEqual(item.sources, (AttachmentSource("name_tree", None, "plots"),))
        self.assertEqual(item.collection_item, ())
        self.assertEqual(item.problems, ())

    def test_missing_metadata_is_none(self):
        objects = catalog(names=tree(b"(x) 4 0 R"))
        objects[4] = b"<< /EF << /F 5 0 R >> >>"
        objects[5] = stream_object("", b"abc")
        item = only(objects)
        self.assertEqual(item.name, "x")  # only the name tree key is left
        for name in ("unicode_name", "file_name", "dos_name", "mac_name", "unix_name", "description",
                     "mime_type", "declared_size", "created", "modified", "checksum", "relationship",
                     "file_system"):
            self.assertIsNone(getattr(item, name), name)
        self.assertEqual(item.problems, ())
        self.assertEqual(item.read(), b"abc")

    def test_name_priority(self):
        objects = catalog(names=tree(b"(key) 4 0 R"))
        objects[5] = embedded()
        for body, expected in (
                (b"<< /EF << /F 5 0 R >> /UF (u) /F (f) /DOS (d) >>", "u"),
                (b"<< /EF << /F 5 0 R >> /F (f) /DOS (d) >>", "f"),
                (b"<< /EF << /F 5 0 R >> /Unix (n) /Mac (m) /DOS (d) >>", "d"),
                (b"<< /EF << /F 5 0 R >> /Unix (n) /Mac (m) >>", "m"),
                (b"<< /EF << /F 5 0 R >> /Unix (n) >>", "n"),
                (b"<< /EF << /F 5 0 R >> /UF () /F (f) >>", "f"),
                (b"<< /EF << /F 5 0 R >> /UF 5 /F [1] >>", "key")):
            objects[4] = body
            self.assertEqual(only(objects).name, expected, body)

    def test_text_strings_are_decoded(self):
        item = only(simple_file(extra="/Desc <FEFF041F04400438043C0435044000210021>"))
        self.assertEqual(item.description, "Пример!!")

    def test_mime_type_name_is_unescaped_and_must_be_a_name(self):
        self.assertEqual(only(simple_file(entries="/Subtype /application#2Fvnd.example+xml ")).mime_type,
                         "application/vnd.example+xml")
        self.assertIsNone(only(simple_file(entries="/Subtype (text/plain) ")).mime_type)
        self.assertIsNone(only(simple_file(entries="/Subtype 12 ")).mime_type)

    def test_params_problems_are_reported_not_raised(self):
        cases = (
            ("/Size (x)", "/Params /Size is not an integer"),
            ("/Size 1.5", "/Params /Size is not an integer"),
            ("/Size -4", "/Params /Size is negative"),
            ("/Size true", "/Params /Size is not an integer"),
            ("/CreationDate (yesterday)", "/CreationDate is not a valid PDF date"),
            ("/ModDate 5", "/ModDate is not a string"),
            ("/CheckSum 12", "/Params /CheckSum is not a string"),
        )
        for params, problem in cases:
            item = only(simple_file(params=params))
            self.assertIn(problem, item.problems, params)
            self.assertIsNone(item.declared_size if "Size" in params else None)
            self.assertEqual(item.read(), PAYLOAD)

    def test_a_params_entry_that_is_not_a_dictionary(self):
        objects = simple_file()
        objects[5] = stream_object("/Params (x)", b"abc")
        item = only(objects)
        self.assertIn("/Params is not a dictionary", item.problems)
        self.assertEqual(item.read(), b"abc")

    def test_invalid_date_keeps_the_raw_text(self):
        item = only(simple_file(params="/ModDate (not a date)"))
        self.assertIsNone(item.modified)
        self.assertEqual(item.modified_raw, "not a date")

    def test_checksum_may_be_a_hex_string_or_a_literal_string(self):
        digest = hashlib.md5(PAYLOAD).digest()
        self.assertEqual(only(simple_file(params="/CheckSum <%s>" % digest.hex())).checksum, digest)
        literal = bytes(bytearray(range(65, 81)))
        self.assertEqual(only(simple_file(params="/CheckSum (%s)" % literal.decode("ascii"))).checksum, literal)

    def test_instances_are_read_only_comparable_and_hashable(self):
        first, second = (only(simple_file()) for _ in range(2))
        self.assertEqual(first, second)
        self.assertEqual(hash(first), hash(second))
        self.assertNotEqual(first, only(simple_file(name="other.txt")))
        self.assertNotEqual(first, 5)
        with self.assertRaises(AttributeError):
            first.name = "x"
        with self.assertRaises(AttributeError):
            del first.name
        with self.assertRaises(AttributeError):
            first.new_attribute = 1
        self.assertIn("note.txt", repr(first))
        with self.assertRaises(TypeError):
            Attachment(nonsense=1)

    def test_a_new_list_each_time(self):
        document = open_bytes(build(simple_file()))
        self.assertIsNot(document.attachments, document.attachments)
        self.assertIsInstance(document.attachments, AttachmentList)
        self.assertFalse(document.attachments.truncated)

    @quiet
    def test_a_document_without_attachments(self):
        self.assertEqual(attachments_of(catalog()), [])
        self.assertEqual(attachments_of(catalog(names=b"/Names << >>")), [])
        self.assertEqual(attachments_of(catalog(names=b"/Names 5 /AF 7")), [])


class SourceTests(unittest.TestCase):

    def test_name_tree_with_kids_and_limits(self):
        objects = catalog(names=b"/Names << /EmbeddedFiles 10 0 R >>")
        objects[10] = b"<< /Kids [11 0 R 12 0 R] >>"
        objects[11] = b"<< /Limits [(a) (b)] /Names [(a) 20 0 R (b) 21 0 R] >>"
        objects[12] = b"<< /Kids [13 0 R] /Limits [(c) (d)] >>"
        objects[13] = b"<< /Limits [(c) (d)] /Names [(c) 22 0 R] >>"
        for number, letter in ((20, "a"), (21, "b"), (22, "c")):
            objects[number] = spec(letter + ".txt", number + 10)
            objects[number + 10] = embedded(letter.encode("ascii"))
        found = attachments_of(objects)
        self.assertEqual([item.name for item in found], ["a.txt", "b.txt", "c.txt"])
        self.assertEqual([item.tree_name for item in found], ["a", "b", "c"])
        self.assertEqual([item.read() for item in found], [b"a", b"b", b"c"])

    def test_limits_are_not_trusted(self):
        objects = catalog(names=b"/Names << /EmbeddedFiles 10 0 R >>")
        objects[10] = b"<< /Limits [(x) (y)] /Names [(a) 4 0 R] >>"
        objects[4] = spec()
        objects[5] = embedded()
        self.assertEqual(len(attachments_of(objects)), 1)

    def test_a_name_tree_that_loops_is_walked_once(self):
        objects = catalog(names=b"/Names << /EmbeddedFiles 10 0 R >>")
        objects[10] = b"<< /Kids [11 0 R 10 0 R] >>"
        objects[11] = b"<< /Kids [10 0 R] /Names [(a) 4 0 R] >>"
        objects[4] = spec()
        objects[5] = embedded()
        found = attachments_of(objects)
        self.assertEqual(len(found), 1)
        self.assertFalse(found.truncated)

    def test_a_kids_array_that_contains_itself(self):
        objects = catalog(names=b"/Names << /EmbeddedFiles 10 0 R >>")
        objects[10] = b"<< /Kids 11 0 R /Names [(a) 4 0 R] >>"
        objects[11] = b"[10 0 R 11 0 R 10 0 R]"
        objects[4] = spec()
        objects[5] = embedded()
        self.assertEqual(len(attachments_of(objects)), 1)

    def test_a_tree_nested_beyond_the_limit_is_truncated(self):
        objects = catalog(names=b"/Names << /EmbeddedFiles 10 0 R >>")
        depth = 6
        for number in range(10, 10 + depth):
            objects[number] = b"<< /Kids [%d 0 R] >>" % (number + 1)
        objects[10 + depth] = b"<< /Names [(deep) 4 0 R] >>"
        objects[4] = spec()
        objects[5] = embedded()
        with mock.patch.object(attachments, "_MAX_TREE_DEPTH", 3):
            found = attachments_of(objects)
        self.assertEqual(len(found), 0)
        self.assertTrue(found.truncated)
        with mock.patch.object(attachments, "_MAX_TREE_DEPTH", depth):
            found = attachments_of(objects)
        self.assertEqual(len(found), 1)
        self.assertFalse(found.truncated)

    def test_a_tree_with_too_many_nodes_is_truncated(self):
        objects = catalog(names=b"/Names << /EmbeddedFiles 10 0 R >>")
        objects[10] = b"<< /Kids [%s] >>" % b" ".join(b"%d 0 R" % n for n in range(11, 31))
        for number in range(11, 31):
            objects[number] = b"<< /Names [(a%d) 4 0 R] >>" % number
        objects[4] = spec()
        objects[5] = embedded()
        with mock.patch.object(attachments, "_MAX_TREE_NODES", 5):
            found = attachments_of(objects)
        self.assertTrue(found.truncated)
        self.assertLessEqual(len(found), 1)

    def test_too_many_entries_stop_the_scan(self):
        objects = catalog(names=tree(b" ".join(b"(n%d) 4 0 R" % n for n in range(10))))
        objects[4] = spec()
        objects[5] = embedded()
        with mock.patch.object(attachments, "_MAX_ENTRIES", 5):
            found = attachments_of(objects)
        self.assertTrue(found.truncated)

    def test_too_many_file_specifications_are_cut_off(self):
        objects = catalog(names=tree(b" ".join(b"(n%d) %d 0 R" % (n, 10 + n) for n in range(6))))
        objects[5] = embedded()
        for n in range(6):
            objects[10 + n] = spec("f%d.txt" % n)
        with mock.patch.object(attachments, "_MAX_ATTACHMENTS", 4):
            found = attachments_of(objects)
        self.assertEqual([item.name for item in found], ["f0.txt", "f1.txt", "f2.txt", "f3.txt"])
        self.assertTrue(found.truncated)

    @quiet
    def test_names_array_oddities(self):
        objects = catalog(names=tree(b"(a) 4 0 R (dangling) 5 0 R (gone) 99 0 R (z) 4 0 R (last)"))
        objects[4] = spec()
        objects[5] = embedded()
        found = attachments_of(objects)
        self.assertEqual(len(found), 1)
        self.assertEqual(sorted(s.name for s in found[0].sources), ["a", "z"])

    def test_duplicate_names_are_all_listed(self):
        objects = catalog(names=tree(b"(same) 4 0 R (same) 6 0 R"))
        objects[4] = spec("report.txt", 5)
        objects[6] = spec("report.txt", 7)
        objects[5] = embedded(b"one")
        objects[7] = embedded(b"two")
        found = attachments_of(objects)
        self.assertEqual([item.name for item in found], ["report.txt", "report.txt"])
        self.assertEqual([item.read() for item in found], [b"one", b"two"])

    def test_empty_and_dangerous_names_are_reported_as_stored(self):
        objects = catalog(names=tree(b"() 4 0 R (../../etc/x) 6 0 R"))
        objects[4] = b"<< /EF << /F 5 0 R >> >>"
        objects[6] = b"<< /EF << /F 5 0 R >> /UF (/abs/../..\\\\evil\\000.txt) >>"
        objects[5] = embedded()
        found = attachments_of(objects)
        self.assertEqual(len(found), 2)
        self.assertIsNone(found[0].name)
        self.assertIn("..", found[1].name)

    def test_the_same_specification_in_every_place_is_listed_once(self):
        objects = catalog(
            names=tree(b"(n) 4 0 R") + b" /AF [4 0 R]", annots=b"/Annots [6 0 R 7 0 R] /AF [4 0 R]")
        objects[4] = spec()
        objects[5] = embedded()
        objects[6] = b"<< /Type /Annot /Subtype /FileAttachment /Rect [0 0 1 1] /FS 4 0 R >>"
        objects[7] = b"<< /Type /Annot /Subtype /Text /Rect [0 0 1 1] /AF [4 0 R] >>"
        found = attachments_of(objects)
        self.assertEqual(len(found), 1)
        self.assertEqual(found[0].sources, (
            AttachmentSource("name_tree", None, "n"),
            AttachmentSource("catalog_af", None, None),
            AttachmentSource("page_af", 1, None),
            AttachmentSource("annotation", 1, None),
            AttachmentSource("annotation_af", 1, None),
        ))

    def test_file_attachment_annotations_on_later_pages(self):
        objects = {
            1: b"<< /Type /Catalog /Pages 2 0 R >>",
            2: b"<< /Type /Pages /Kids [3 0 R 8 0 R] /Count 2 >>",
            3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 9 9] /Annots [6 0 R 7 0 R] >>",
            8: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 9 9] /Annots [9 0 R] >>",
            6: b"<< /Type /Annot /Subtype /Link /Rect [0 0 1 1] /FS 4 0 R >>",
            7: b"<< /Type /Annot /Subtype /FileAttachment /Rect [0 0 1 1] /Contents (c) /FS 4 0 R >>",
            9: b"<< /Type /Annot /Subtype /FileAttachment /Rect [0 0 1 1] /FS << /F (inline.txt) /EF << /F 5 0 R >> >> >>",
            4: spec("annotated.txt", 5),
            5: embedded(),
        }
        found = attachments_of(objects)
        self.assertEqual([item.name for item in found], ["annotated.txt", "inline.txt"])
        self.assertEqual(found[0].sources, (AttachmentSource("annotation", 1, None),))
        self.assertEqual(found[1].sources, (AttachmentSource("annotation", 2, None),))
        self.assertEqual(found[1].read(), PAYLOAD)

    def test_associated_files_carry_their_relationship(self):
        objects = catalog(extra=b"/AF [4 0 R 6 0 R]")
        objects[4] = spec("invoice.xml", 5, "/AFRelationship /Alternative")
        objects[6] = spec("terms.txt", 5, "/AFRelationship /Supplement")
        objects[5] = embedded()
        found = attachments_of(objects)
        self.assertEqual([(i.name, i.relationship) for i in found],
                         [("invoice.xml", "Alternative"), ("terms.txt", "Supplement")])
        self.assertTrue(all(i.sources == (AttachmentSource("catalog_af", None, None),) for i in found))

    def test_a_damaged_page_tree_still_lists_the_name_tree(self):
        objects = catalog(names=tree(b"(a) 4 0 R"))
        objects[4] = spec()
        objects[5] = embedded()
        document = open_bytes(build(objects))
        with mock.patch.object(PDFDocument, "page", side_effect=NavigationException("damaged")):
            self.assertEqual(len(document.attachments), 1)

    @quiet
    def test_annotation_and_page_entries_of_the_wrong_type_are_skipped(self):
        objects = catalog(annots=b"/Annots [5 6 0 R (x) 7 0 R] /AF 5")
        objects[6] = b"[1 2]"
        objects[7] = b"<< /Type /Annot /Subtype /FileAttachment /FS 99 0 R /AF (x) >>"
        self.assertEqual(attachments_of(objects), [])
        self.assertEqual(attachments_of(catalog(annots=b"/Annots 5")), [])


class SpecificationTests(unittest.TestCase):

    def test_external_file_specifications_are_listed_without_data(self):
        objects = catalog(names=tree(b"(a) 4 0 R (b) 6 0 R (c) (just a path.txt)"))
        objects[4] = b"<< /Type /Filespec /FS /URL /F (https://example.org/data.csv) /Desc (remote) >>"
        objects[6] = b"<< /Type /Filespec /F (\\\\server\\share\\x.doc) >>"
        found = attachments_of(objects)
        self.assertEqual(len(found), 3)
        for item in found:
            self.assertFalse(item.has_embedded_data)
            with self.assertRaises(AttachmentError):
                item.read()
            with self.assertRaises(AttachmentError):
                item.check()
            with self.assertRaises(AttachmentError):
                item.open()
        self.assertEqual(found[0].file_system, "URL")
        self.assertEqual(found[0].name, "https://example.org/data.csv")
        self.assertEqual(found[2].name, "just a path.txt")
        self.assertIn("string", found[2].problems[0])

    @quiet
    def test_embedded_file_dictionary_variants(self):
        objects = catalog(names=tree(b"(a) 4 0 R"))
        objects[5] = embedded()
        objects[6] = b"[1]"
        for body, problem, has_data in (
                (b"<< /F (a) /EF << /UF 5 0 R >> >>", "/EF has no /F entry, the /UF stream is used", True),
                (b"<< /F (a) /EF << /DOS 5 0 R >> >>", "/EF has no /F entry, the /DOS stream is used", True),
                (b"<< /F (a) /EF << >> >>", "/EF has no embedded file stream", False),
                (b"<< /F (a) /EF << /F (nope) >> >>", "/EF /F is not a stream", False),
                (b"<< /F (a) /EF << /F 6 0 R >> >>", "/EF /F is not a stream", False),
                (b"<< /F (a) /EF << /F 99 0 R >> >>", "/EF has no embedded file stream", False),
                (b"<< /F (a) /EF 5 >>", "/EF is not a dictionary", False),
                (b"<< /F (a) /EF [5 0 R] >>", "/EF is not a dictionary", False)):
            objects[4] = body
            item = only(objects)
            self.assertIn(problem, item.problems, body)
            self.assertEqual(item.has_embedded_data, has_data, body)
            if has_data:
                self.assertEqual(item.read(), PAYLOAD)

    def test_the_f_stream_wins_over_the_other_platform_streams(self):
        objects = catalog(names=tree(b"(a) 4 0 R"))
        objects[4] = b"<< /F (a) /EF << /F 5 0 R /UF 6 0 R /DOS 6 0 R >> >>"
        objects[5] = embedded(b"from F")
        objects[6] = embedded(b"from UF")
        item = only(objects)
        self.assertEqual(item.read(), b"from F")
        self.assertEqual(item.problems, ())

    def test_direct_and_indirect_objects(self):
        objects = catalog(names=tree(
            b"(a) << /F (direct.txt) /EF << /F 5 0 R >> /Desc (inline) >> (b) 6 0 R"))
        objects[5] = embedded(b"payload", params="/Params-ignored 1")
        objects[6] = b"<< /F 7 0 R /Desc 8 0 R /EF 9 0 R /AFRelationship 10 0 R >>"
        objects[7] = b"(indirect.txt)"
        objects[8] = b"(described elsewhere)"
        objects[9] = b"<< /F 5 0 R >>"
        objects[10] = b"/Source"
        direct, indirect = attachments_of(objects)
        self.assertEqual((direct.name, direct.description), ("direct.txt", "inline"))
        self.assertEqual((indirect.name, indirect.description, indirect.relationship),
                         ("indirect.txt", "described elsewhere", "Source"))
        self.assertEqual(direct.read(), indirect.read())

    def test_streams_params_may_be_indirect(self):
        objects = simple_file()
        objects[5] = stream_object("/Subtype 6 0 R /Params 7 0 R", zlib.compress(PAYLOAD)).replace(
            b"/Params", b"/Filter /FlateDecode /Params")
        objects[6] = b"/text#2Fplain"
        objects[7] = b"<< /Size 8 0 R /CheckSum 9 0 R >>"
        objects[8] = b"%d" % len(PAYLOAD)
        objects[9] = b"<%s>" % md5_hex(PAYLOAD).encode("ascii")
        item = only(objects)
        self.assertEqual((item.mime_type, item.declared_size), ("text/plain", len(PAYLOAD)))
        self.assertEqual(item.check().checksum_matches, True)

    @quiet
    def test_a_damaged_object_in_the_list_does_not_hide_the_others(self):
        objects = catalog(names=tree(b"(a) 4 0 R (b) 6 0 R"))
        objects[4] = b"<< /F (a) /EF << /F 5 0 R >> >>"
        objects[5] = embedded()
        objects[6] = b"<< /F (broken /EF"
        found = attachments_of(objects)
        self.assertIn("a", [item.name for item in found])

    def test_the_embedded_stream_is_not_decoded_to_list_it(self):
        document = open_bytes(build(simple_file()))
        with mock.patch.object(attachments, "apply_filter_multi") as decode:
            found = document.attachments
            self.assertEqual(len(found), 1)
            self.assertEqual(decode.call_count, 0)
        with mock.patch.object(attachments, "apply_filter_multi", return_value=b"x") as decode:
            found[0].read()
            found[0].check()
            self.assertEqual(decode.call_count, 2)

    def test_nothing_is_cached_between_reads(self):
        item = only(simple_file())
        first, second = item.read(), item.read()
        self.assertEqual(first, second)
        self.assertEqual(item.open().read(), PAYLOAD)


class ReadTests(unittest.TestCase):

    def test_read_open_and_check(self):
        params = "/Size %d /CheckSum <%s>" % (len(PAYLOAD), md5_hex(PAYLOAD))
        item = only(simple_file(params=params))
        self.assertEqual(item.read(), PAYLOAD)
        handle = item.open()
        self.assertEqual(handle.read(), PAYLOAD)
        result = item.check()
        self.assertIsInstance(result, AttachmentCheck)
        self.assertEqual(result, AttachmentCheck(
            PAYLOAD, len(PAYLOAD), len(PAYLOAD), True, md5_hex(PAYLOAD), True, ()))

    def test_unfiltered_and_filter_chain(self):
        self.assertEqual(only(simple_file(compress=False)).read(), PAYLOAD)
        objects = simple_file()
        objects[5] = stream_object("/Filter [/ASCIIHexDecode /FlateDecode] /Params << >>",
                                   zlib.compress(PAYLOAD).hex().encode("ascii") + b">")
        self.assertEqual(only(objects).read(), PAYLOAD)

    def test_a_declared_size_that_differs_is_reported_not_trusted(self):
        for declared in (len(PAYLOAD) + 5, 3, 0):
            item = only(simple_file(params="/Size %d" % declared))
            result = item.check()
            self.assertEqual(result.data, PAYLOAD)
            self.assertEqual((result.size, result.declared_size, result.size_matches),
                             (len(PAYLOAD), declared, False))
            self.assertEqual(len(result.diagnostics), 1)
            self.assertIn("/Size declares %d" % declared, result.diagnostics[0])
            self.assertIsNone(result.checksum_matches)

    def test_a_checksum_that_differs_is_reported_not_trusted(self):
        item = only(simple_file(params="/CheckSum <%s>" % md5_hex(b"other")))
        result = item.check()
        self.assertEqual(result.data, PAYLOAD)
        self.assertIs(result.checksum_matches, False)
        self.assertEqual(result.md5, md5_hex(PAYLOAD))
        self.assertIn("MD5", result.diagnostics[0])
        self.assertIsNone(result.size_matches)

    def test_both_metadata_disagreements_at_once(self):
        item = only(simple_file(params="/Size 1 /CheckSum <%s>" % md5_hex(b"other")))
        self.assertEqual(len(item.check().diagnostics), 2)

    def test_a_checksum_of_the_wrong_length_is_not_compared(self):
        result = only(simple_file(params="/CheckSum <0011>")).check()
        self.assertIsNone(result.checksum_matches)
        self.assertIn("2 bytes instead of 16", result.diagnostics[0])

    def test_missing_metadata_gives_no_diagnostics(self):
        result = only(simple_file()).check()
        self.assertEqual((result.size_matches, result.checksum_matches, result.diagnostics),
                         (None, None, ()))

    def test_md5_missing_from_this_python(self):
        item = only(simple_file(params="/CheckSum <%s>" % md5_hex(PAYLOAD)))
        with mock.patch.object(attachments.hashlib, "md5", side_effect=ValueError("disabled")):
            result = item.check()
        self.assertEqual(result.data, PAYLOAD)
        self.assertIsNone(result.md5)
        self.assertIsNone(result.checksum_matches)
        self.assertIn("MD5 is not available", result.diagnostics[0])

    def test_md5_without_the_usedforsecurity_keyword(self):
        calls = []

        def old_md5(data):
            calls.append(data)
            return hashlib.sha1(data)

        with mock.patch.object(attachments.hashlib, "md5", side_effect=old_md5):
            self.assertEqual(attachments._md5(b"abc"), hashlib.sha1(b"abc").hexdigest())
        self.assertEqual(calls, [b"abc"])

    def test_read_logs_the_differences_check_returns_them(self):
        item = only(simple_file(params="/Size 1"))
        with self.assertLogs("pdfreader.attachments", level="WARNING") as logged:
            item.read()
        self.assertIn("/Size declares 1", logged.output[0])

    def test_a_truncated_stream_shows_up_as_a_size_difference(self):
        objects = simple_file(params="/Size %d" % len(PAYLOAD))
        objects[5] = stream_object("/Filter /FlateDecode /Params << /Size %d >>" % len(PAYLOAD),
                                   zlib.compress(PAYLOAD)[:-8])
        with mock.patch("pdfreader.filters.flate.log"):
            result = only(objects).check()
        self.assertFalse(result.size_matches)

    def test_an_undecodable_stream_raises_attachment_error(self):
        objects = simple_file()
        objects[5] = stream_object("/Filter /NoSuchDecode", b"abc")
        item = only(objects)
        with mock.patch("pdfreader.types.native.log"):
            with self.assertRaises(AttachmentError) as caught:
                item.read()
        self.assertNotIsInstance(caught.exception, AttachmentLimitError)
        self.assertIsInstance(caught.exception, ValueError)
        self.assertIsInstance(caught.exception, PDFException)
        self.assertIsInstance(caught.exception.__cause__, PDFException)

    def test_an_unreadable_filter_entry_raises_attachment_error(self):
        item = only(simple_file())
        with mock.patch.object(type(item._stream), "_filter_entries", side_effect=NavigationException("x")):
            with self.assertRaises(AttachmentError):
                item.read()

    def test_a_closed_document_cannot_be_read(self):
        document = open_bytes(build(simple_file()))
        item = document.attachments[0]
        document.close()
        with self.assertRaises(NavigationException):
            item.read()
        with self.assertRaises(NavigationException):
            document.attachments

    def test_invalid_max_bytes(self):
        item = only(simple_file())
        for bad in (-1, True, 1.5, "10"):
            with self.assertRaises(ValueError):
                item.read(max_bytes=bad)


class SizeLimitTests(unittest.TestCase):

    def test_a_decoded_size_above_the_limit_raises_while_decoding(self):
        item = only(simple_file(data=b"\0" * (4 * 1024 * 1024)))
        with self.assertRaises(AttachmentLimitError) as caught:
            item.read(max_bytes=1000)
        self.assertIsInstance(caught.exception, AttachmentError)
        self.assertIn("1000", str(caught.exception))
        self.assertEqual(item.read(max_bytes=4 * 1024 * 1024), b"\0" * (4 * 1024 * 1024))

    def test_the_limit_stops_the_decoder_early(self):
        item = only(simple_file(data=b"\0" * (8 * 1024 * 1024)))
        produced = []
        real = zlib.decompressobj

        def spy(*args, **kwargs):
            inflater = real(*args, **kwargs)
            decompress = inflater.decompress

            class Spy(object):
                def __getattr__(self, name):
                    return getattr(inflater, name)

                def decompress(self, chunk, limit=0):
                    result = decompress(chunk, limit) if limit else decompress(chunk)
                    produced.append(len(result))
                    return result

            return Spy()

        with mock.patch("pdfreader.filters.flate.zlib.decompressobj", side_effect=spy):
            with self.assertRaises(AttachmentLimitError):
                item.read(max_bytes=10000)
        self.assertLess(sum(produced), 1024 * 1024)

    def test_the_limit_is_exact(self):
        item = only(simple_file())
        size = len(PAYLOAD)
        self.assertEqual(item.read(max_bytes=size), PAYLOAD)
        with self.assertRaises(AttachmentLimitError):
            item.read(max_bytes=size - 1)
        with self.assertRaises(AttachmentLimitError):
            only(simple_file(compress=False)).read(max_bytes=size - 1)
        with self.assertRaises(AttachmentLimitError):
            item.open(max_bytes=0)
        with self.assertRaises(AttachmentLimitError):
            item.check(max_bytes=0)

    def test_the_declared_size_does_not_decide_the_limit(self):
        small = only(simple_file(params="/Size 1"))
        self.assertEqual(small.read(), PAYLOAD)  # the declared size says 1, the data is longer
        big = only(simple_file(params="/Size 999999999999"))
        self.assertEqual(big.read(), PAYLOAD)  # a huge declared size is not an error either

    def test_other_filters_are_capped_too(self):
        objects = simple_file()
        objects[5] = stream_object("/Filter /RunLengthDecode", bytes(bytearray([200, 7, 128])))
        item = only(objects)
        self.assertEqual(len(item.read()), 257 - 200)
        with self.assertRaises(AttachmentLimitError):
            item.read(max_bytes=10)

    def test_the_default_limit_and_no_limit(self):
        item = only(simple_file())
        self.assertEqual(attachments.DEFAULT_MAX_BYTES, 256 * 1024 * 1024)
        self.assertEqual(item.read(max_bytes=None), PAYLOAD)

    def test_the_global_filter_limit_still_applies_without_a_cap(self):
        item = only(simple_file(data=b"\0" * 100000))
        with mock.patch.object(limits, "MAX_DECODED_SIZE", 1000):
            with self.assertRaises(AttachmentLimitError):
                item.read(max_bytes=None)
            with self.assertRaises(AttachmentLimitError):
                item.read(max_bytes=10 ** 9)

    def test_the_cap_is_restored_and_never_raises_the_global_limit(self):
        item = only(simple_file())
        item.read(max_bytes=1000)
        self.assertEqual(limits.maximum(), limits.MAX_DECODED_SIZE)
        with self.assertRaises(AttachmentLimitError):
            item.read(max_bytes=1)
        self.assertEqual(limits.maximum(), limits.MAX_DECODED_SIZE)
        with mock.patch.object(limits, "MAX_DECODED_SIZE", 5):
            with limits.decoded_size_cap(100):
                self.assertEqual(limits.maximum(), 5)
        with limits.decoded_size_cap(100):
            with limits.decoded_size_cap(10):
                self.assertEqual(limits.maximum(), 10)
            with limits.decoded_size_cap(1000):
                self.assertEqual(limits.maximum(), 100)
            with limits.decoded_size_cap(None):
                self.assertEqual(limits.maximum(), 100)
        with mock.patch.object(limits, "MAX_DECODED_SIZE", None):
            self.assertIsNone(limits.maximum())
            with limits.decoded_size_cap(7):
                self.assertEqual(limits.maximum(), 7)

    def test_the_cap_does_not_leak_into_other_threads(self):
        import threading
        seen = []
        with limits.decoded_size_cap(3):
            worker = threading.Thread(target=lambda: seen.append(limits.maximum()))
            worker.start()
            worker.join(10)
        self.assertEqual(seen, [limits.MAX_DECODED_SIZE])


class RaisingDict(dict):
    """A dictionary whose reads hit a safety limit."""

    def get(self, key, default=None):
        raise ParserLimitError("limit")


class ReachedLimitTests(unittest.TestCase):
    """A safety limit that trips while the attachments are read must not look like damage."""

    def document(self):
        objects = catalog(names=tree(b"(a) 4 0 R"), annots=b"/Annots [6 0 R]")
        objects[4] = spec()
        objects[5] = embedded()
        objects[6] = b"<< /Type /Annot /Subtype /FileAttachment /FS 4 0 R >>"
        return open_bytes(build(objects))

    def test_a_read_that_hits_a_limit_is_raised(self):
        with self.assertRaises(ParserLimitError):
            attachments._get(RaisingDict(), "EF")
        with self.assertRaises(ParserLimitError):
            attachments._attr(_RaisingStream(), "Params")

    def test_the_object_reads_raise_a_reached_limit(self):
        document = self.document()
        with mock.patch.object(PDFDocument, "build", side_effect=ParserLimitError("limit")):
            with self.assertRaises(ParserLimitError):
                document.attachments

    def test_the_catalog_lookup_raises_a_reached_limit(self):
        document = self.document()
        document.__dict__["root"] = RaisingDict()
        with self.assertRaises(ParserLimitError):
            document.attachments

    def test_the_page_reads_raise_a_reached_limit(self):
        document = self.document()
        with mock.patch.object(PDFDocument, "page", side_effect=ParserLimitError("limit")):
            with self.assertRaises(ParserLimitError):
                document.attachments

    def test_the_annotation_reads_raise_a_reached_limit(self):
        document = self.document()
        pages = [RaisingDict(), None]

        def page(number):
            if number >= 2:
                raise IndexError(number)  # a regression fails, it never loops
            return pages[0]

        with mock.patch.object(PDFDocument, "page", side_effect=page):
            with self.assertRaises(ParserLimitError):
                document.attachments

    def test_building_an_attachment_raises_a_reached_limit(self):
        document = self.document()
        with mock.patch.object(attachments, "_build_attachment", side_effect=ParserLimitError("limit")):
            with self.assertRaises(ParserLimitError):
                document.attachments

    def test_the_portfolio_raises_a_reached_limit(self):
        document = self.document()
        with mock.patch.object(attachments, "_get", side_effect=ParserLimitError("limit")):
            with self.assertRaises(ParserLimitError):
                document.portfolio

    def test_reading_the_data_raises_a_reached_limit(self):
        item = self.document().attachments[0]
        with mock.patch.object(type(item._stream), "_filter_entries", side_effect=ParserLimitError("limit")):
            with self.assertRaises(ParserLimitError):
                item.read()
        with mock.patch.object(attachments, "apply_filter_multi", side_effect=ParserLimitError("limit")):
            with self.assertRaises(ParserLimitError) as caught:
                item.check()
        self.assertNotIsInstance(caught.exception, AttachmentError)

    def test_a_damaged_object_is_still_partial_not_raised(self):
        document = self.document()
        with mock.patch.object(PDFDocument, "build", side_effect=NavigationException("damaged")):
            self.assertEqual(document.attachments, [])


class _RaisingStream(object):
    def __getattr__(self, name):
        raise ParserLimitError("limit")


def pdf_with_collection(collection=b"", extra_spec=""):
    objects = catalog(names=tree(b"(a) 4 0 R (b) 6 0 R"), extra=b"/Collection %s" % collection)
    objects[4] = spec("first.txt", 5, "/CI 7 0 R")
    objects[6] = spec("second.txt", 5)
    objects[5] = embedded()
    objects[7] = (b"<< /Type /CollectionItem /Subject (Garden plots) /Weight 12.5 /Count 3 /Day (D:20240305000000Z) "
                  b"/Rich << /Type /CollectionSubitem /D (Plot 9) /P (Re: ) >> /Odd [1] /Name /Ref >>")
    return objects


class PortfolioTests(unittest.TestCase):

    SCHEMA = (b"<< /Type /Collection /View /T /D (first.txt) "
              b"/Schema << /Type /CollectionSchema "
              b"/Subject << /Type /CollectionField /Subtype /S /N (Subject) /O 1 /V true /E false >> "
              b"/Day << /Subtype /D /N <FEFF0044> /O 2 /V 5 >> "
              b"/Weight /not-a-dict /Count << /Subtype /N /N (Count) >> >> "
              b"/Sort << /S [/Subject /Day 3] /A [false true] >> >>")

    @quiet
    def test_no_collection_means_no_portfolio(self):
        document = open_bytes(build(simple_file()))
        self.assertIsNone(document.portfolio)
        for value in (b"5", b"[1]", b"(x)", b"99 0 R"):
            objects = catalog(extra=b"/Collection " + value)
            self.assertIsNone(open_bytes(build(objects)).portfolio)

    def test_schema_view_sort_and_initial_document(self):
        portfolio = open_bytes(build(pdf_with_collection(self.SCHEMA))).portfolio
        self.assertIsInstance(portfolio, Portfolio)
        self.assertEqual(portfolio.view, "T")
        self.assertEqual(portfolio.initial_document, "first.txt")
        self.assertEqual(portfolio.schema, (
            CollectionField("Subject", "Subject", "S", 1, True, False),
            CollectionField("Day", "D", "D", 2, None, None),
            CollectionField("Count", "Count", "N", None, None, None),
        ))
        self.assertEqual(portfolio.sort, (("Subject", False), ("Day", True)))
        self.assertFalse(portfolio.truncated)
        self.assertIn("fields=3", repr(portfolio))
        self.assertEqual(portfolio, open_bytes(build(pdf_with_collection(self.SCHEMA))).portfolio)
        with self.assertRaises(AttributeError):
            portfolio.view = "D"

    def test_an_empty_collection(self):
        portfolio = open_bytes(build(pdf_with_collection(b"<< >>"))).portfolio
        self.assertEqual((portfolio.schema, portfolio.view, portfolio.initial_document, portfolio.sort),
                         ((), None, None, ()))

    def test_sort_forms(self):
        for sort, expected in (
                (b"<< /S /Subject /A false >>", (("Subject", False),)),
                (b"<< /S /Subject >>", (("Subject", True),)),
                (b"<< /S [/a /b] /A true >>", (("a", True), ("b", True))),
                (b"<< /S (x) >>", ()),
                (b"5", ())):
            collection = b"<< /Sort %s >>" % sort
            self.assertEqual(open_bytes(build(pdf_with_collection(collection))).portfolio.sort, expected, sort)

    def test_per_file_values(self):
        first, second = attachments_of(pdf_with_collection(self.SCHEMA))
        self.assertEqual(second.collection_item, ())
        values = dict((entry.key, entry) for entry in first.collection_item)
        self.assertEqual(values["Subject"], CollectionEntry("Subject", "Garden plots", None))
        self.assertEqual(values["Weight"].value, 12.5)
        self.assertEqual(values["Count"].value, 3)
        self.assertEqual(values["Rich"], CollectionEntry("Rich", "Plot 9", "Re: "))
        self.assertEqual(values["Name"], CollectionEntry("Name", "Ref", None))
        self.assertEqual(values["Odd"].value, None)
        self.assertNotIn("Type", values)
        # a date field of the schema is parsed, any other text stays text
        self.assertIsInstance(values["Day"].value, datetime.datetime)
        self.assertEqual(values["Day"].value.year, 2024)

    def test_values_without_a_schema_stay_text(self):
        objects = pdf_with_collection(b"<< >>")
        first = attachments_of(objects)[0]
        values = dict((entry.key, entry.value) for entry in first.collection_item)
        self.assertEqual(values["Day"], "D:20240305000000Z")

    def test_a_ci_entry_that_is_not_a_dictionary(self):
        objects = pdf_with_collection(self.SCHEMA)
        objects[7] = b"(text)"
        first = attachments_of(objects)[0]
        self.assertEqual(first.collection_item, ())
        self.assertIn("/CI is not a dictionary", first.problems)

    def test_a_cut_off_schema_is_marked(self):
        schema = b"<< /Schema << %s >> >>" % b" ".join(
            b"/F%d << /Subtype /S /N (n) >>" % n for n in range(8))
        with mock.patch.object(attachments, "_MAX_COLLECTION_ENTRIES", 5):
            portfolio = open_bytes(build(pdf_with_collection(schema))).portfolio
        self.assertEqual(len(portfolio.schema), 5)
        self.assertTrue(portfolio.truncated)


class EncryptedTests(unittest.TestCase):

    USER = prepare("user-word")
    OWNER = prepare("owner-word")

    def encrypt_text(self, filters):
        text = encrypt_dictionary_text(make_encryption_values(self.USER, self.OWNER))
        return text.replace("/StmF /StdCF", filters).encode("ascii")

    def build(self, filters, stream_entries="", payload_stream=True, crypt_identity=False):
        """Object 5 is an embedded stream encrypted with the file key unless it is marked
        ``Identity``; object 2 is a page tree stream-free file around it."""
        secret = b"<" + encrypt_data(4, b"cipher.txt").hex().encode("ascii") + b">"
        data = encrypt_data(5, PAYLOAD)
        entries = stream_entries
        if crypt_identity:
            data = PAYLOAD
            entries = "/Filter [/Crypt] /DecodeParms [<< /Type /CryptFilterDecodeParms /Name /Identity >>]"
        objects = catalog(names=tree(b"(k) 4 0 R"))
        objects[4] = b"<< /Type /Filespec /F " + secret + b" /EF << /F 5 0 R >> >>"
        objects[5] = stream_object("/Type /EmbeddedFile %s /Params << /Size %d >>" % (entries, len(PAYLOAD)), data)
        objects[6] = self.encrypt_text(filters)
        file_id = FILE_ID.hex().encode("ascii")
        return build(objects, trailer_extra=b"/Encrypt 6 0 R /ID [<%s> <%s>]" % (file_id, file_id),
                     header=b"%PDF-2.0\n")

    def test_an_encrypted_file_with_the_default_stream_filter(self):
        for password in ("user-word", "owner-word"):
            item = open_bytes(self.build("/StmF /StdCF"), password=password).attachments[0]
            self.assertEqual(item.name, "cipher.txt")
            result = item.check()
            self.assertEqual((result.data, result.size_matches), (PAYLOAD, True))

    def test_the_embedded_file_crypt_filter_is_used_for_embedded_files(self):
        data = self.build("/StmF /Identity /EFF /StdCF")
        item = open_bytes(data, password="user-word").attachments[0]
        self.assertEqual(item.read(), PAYLOAD)

    def test_the_embedded_file_filter_may_be_identity_while_streams_are_encrypted(self):
        objects = catalog(names=tree(b"(k) 4 0 R"))
        objects[4] = b"<< /F (plain.txt) /EF << /F 5 0 R >> >>"
        objects[5] = stream_object("/Type /EmbeddedFile", PAYLOAD)
        objects[6] = self.encrypt_text("/StmF /StdCF /EFF /Identity")
        file_id = FILE_ID.hex().encode("ascii")
        data = build(objects, trailer_extra=b"/Encrypt 6 0 R /ID [<%s> <%s>]" % (file_id, file_id),
                     header=b"%PDF-2.0\n")
        self.assertEqual(open_bytes(data, password="user-word").attachments[0].read(), PAYLOAD)

    def test_an_explicit_crypt_filter_wins_over_the_embedded_file_filter(self):
        data = self.build("/StmF /Identity /EFF /StdCF", crypt_identity=True)
        self.assertEqual(open_bytes(data, password="user-word").attachments[0].read(), PAYLOAD)

    def test_a_stream_that_is_not_an_embedded_file_uses_the_stream_filter(self):
        # the same encrypted stream without /Type /EmbeddedFile is decrypted with /StmF (Identity here)
        data = self.build("/StmF /Identity /EFF /StdCF").replace(b"/Type /EmbeddedFile", b"/Type /Other        ")
        item = open_bytes(data, password="user-word").attachments[0]
        self.assertNotEqual(item.read(), PAYLOAD)

    def test_an_unusable_embedded_file_filter_is_ignored(self):
        for eff in ("/EFF /Nope", "/EFF 5", "/EFF [/StdCF]"):
            with mock.patch("pdfreader.securityhandler.log"):
                data = self.build("/StmF /StdCF " + eff)
                item = open_bytes(data, password="user-word").attachments[0]
            self.assertEqual(item.read(), PAYLOAD, eff)

    def test_a_wrong_password_is_rejected(self):
        from .exceptions import InvalidPasswordError
        with self.assertRaises(InvalidPasswordError):
            open_bytes(self.build("/StmF /StdCF"), password="wrong")


class ExampleFileTests(unittest.TestCase):

    def test_the_example_pdf(self):
        with open(SAMPLE, "rb") as handle:
            document = PDFDocument(handle)
            found = document.attachments
            self.assertGreaterEqual(len(found), 4)
            self.assertFalse(found.truncated)
            by_name = {}
            for item in found:
                by_name.setdefault(item.name, []).append(item)
            self.assertEqual(len(by_name["minutes.txt"]), 2)  # a duplicate name
            for item in found:
                if item.has_embedded_data:
                    item.check()
            self.assertEqual(document.portfolio.view, "D")


class QuietTests(unittest.TestCase):

    def test_logging_is_quiet_for_a_normal_file(self):
        records = []

        class Collect(logging.Handler):
            def emit(self, record):
                records.append(record)

        handler = Collect()
        logger = logging.getLogger("pdfreader")
        logger.addHandler(handler)
        previous = logger.level
        logger.setLevel(logging.DEBUG)
        try:
            item = only(simple_file(params="/Size %d" % len(PAYLOAD)))
            item.read()
        finally:
            logger.removeHandler(handler)
            logger.setLevel(previous)
        self.assertEqual([r.getMessage() for r in records if r.levelno >= logging.WARNING], [])


if __name__ == "__main__":
    unittest.main()
