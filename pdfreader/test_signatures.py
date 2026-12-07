"""Signature metadata (``PDFDocument.signatures``).

The files are written here from scratch, with a small DER encoder that shares no code
with the reader. They carry a hand-built CMS skeleton, not a real signature: the tests
check what the reader reports as stored.
"""
import datetime
import io
import logging
import os
import unittest

from . import PDFDocument, Signature
from .exceptions import NavigationException
from .signatures import _cms_certificates, _trim_padding
from .test_encryption_r6 import (
    FILE_ID, encrypt_data, encrypt_dictionary_text, make_encryption_values, prepare,
)

SAMPLE = os.path.join(
    os.path.dirname(os.path.dirname(__file__)),
    "doc", "examples", "pdfs", "signed-seed-agreement.pdf",
)


def der(tag, body):
    if len(body) < 0x80:
        head = bytes(bytearray([tag, len(body)]))
    else:
        size = len(body).to_bytes((len(body).bit_length() + 7) // 8, "big")
        head = bytes(bytearray([tag, 0x80 | len(size)])) + size
    return head + body


def cms(certificates=(b"cert-one",), signed_data_tag=0x30, with_certificates=True, extra_elements=()):
    """A CMS ContentInfo skeleton; each certificate is a DER SEQUENCE of a UTF8String."""
    parts = [
        der(0x02, b"\x01"),
        der(0x31, der(0x30, der(0x06, b"\x60\x86\x48\x01\x65\x03\x04\x02\x01"))),
        der(0x30, der(0x06, b"\x2a\x86\x48\x86\xf7\x0d\x01\x07\x01")),
    ]
    if with_certificates:
        items = [der(0x30, der(0x0C, c)) for c in certificates]
        items[1:1] = list(extra_elements)
        parts.append(der(0xA0, b"".join(items)))
    parts.append(der(0x31, b""))
    return der(0x30, der(0x06, b"\x2a\x86\x48\x86\xf7\x0d\x01\x07\x02") +
               der(0xA0, der(signed_data_tag, b"".join(parts))))


def certificate(text):
    return der(0x30, der(0x0C, text))


def ber(tag, *children):
    """A BER element with an indefinite length and end-of-contents octets."""
    return bytes(bytearray([tag, 0x80])) + b"".join(children) + b"\x00\x00"


def cms_ber(certificates=(b"cert-one",), segmented=False, indefinite_certificates=False,
            indefinite_set=True):
    """The same skeleton as :func:`cms` using indefinite lengths where BER allows them."""
    if segmented:
        content = ber(0xA0, ber(0x24, der(0x04, b"fictional "), der(0x04, b"payload")))
    else:
        content = der(0xA0, der(0x04, b"fictional payload"))
    encap = ber(0x30, der(0x06, b"\x2a\x86\x48\x86\xf7\x0d\x01\x07\x01"), content)
    if indefinite_certificates:
        items = [ber(0x30, der(0x0C, c)) for c in certificates]
    else:
        items = [certificate(c) for c in certificates]
    cert_set = ber(0xA0, *items) if indefinite_set else der(0xA0, b"".join(items))
    signed = ber(
        0x30, der(0x02, b"\x01"),
        ber(0x31, ber(0x30, der(0x06, b"\x60\x86\x48\x01\x65\x03\x04\x02\x01"))),
        encap, cert_set, ber(0x31),
    )
    return ber(0x30, der(0x06, b"\x2a\x86\x48\x86\xf7\x0d\x01\x07\x02"), ber(0xA0, signed))


def assemble(objects, root=1, trailer_extra=b"", header=b"%PDF-1.7\n"):
    """A file with a classic cross-reference table from ``{number: body}``."""
    out = bytearray(header)
    offsets = {}
    for number in sorted(objects):
        offsets[number] = len(out)
        out += b"%d 0 obj\n" % number + objects[number] + b"\nendobj\n"
    size = max(objects) + 1
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % size
    for number in range(1, size):
        if number in offsets:
            out += b"%010d 00000 n \n" % offsets[number]
        else:
            out += b"0000000000 65535 f \n"
    out += b"trailer\n<< /Size %d /Root %d 0 R %s >>\nstartxref\n%d\n%%%%EOF\n" % (
        size, root, trailer_extra, start)
    return bytes(out)


PLACEHOLDER = b"/ByteRange [%-2d %-10d %-10d %-10d]"


def patch_byte_range(data, gap, byte_range=None):
    """Writes the numbers that surround ``gap`` (the ``<...>`` text) into the placeholder."""
    start = data.index(gap)
    end = start + len(gap)
    numbers = byte_range or (0, start, end, len(data) - end)
    old = PLACEHOLDER % (0, 0, 0, 0)
    position = data.index(old)
    new = PLACEHOLDER % tuple(numbers)
    assert len(new) == len(old), numbers
    return data[:position] + new + data[position + len(old):]


def signed_file(sig_entries=b"", value=None, size=256, byte_range=None,
                field=b"/FT /Sig /T (Sig1) /V 5 0 R", acro_form=None, extra_objects=None,
                catalog_extra=b"", sig_type=b"/Type /Sig", sub_filter=b"/adbe.pkcs7.detached",
                contents=None, patch=True):
    """A one-page file with one signature field (object 4) whose /V is object 5."""
    value = cms() if value is None else value
    if contents is None:
        hexadecimal = (value + b"\x00" * (size - len(value))).hex().upper().encode("ascii")
        contents = b"<" + hexadecimal + b">"
    objects = {
        1: b"<< /Type /Catalog /Pages 2 0 R %s %s >>" % (
            acro_form if acro_form is not None else b"/AcroForm << /Fields [4 0 R] >>", catalog_extra),
        2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] /Annots [4 0 R] >>",
        4: b"<< /Type /Annot /Subtype /Widget %s >>" % field,
        5: b"<< %s /Filter /Adobe.PPKLite /SubFilter %s %s /Contents %s %s >>" % (
            sig_type, sub_filter, PLACEHOLDER % (0, 0, 0, 0), contents, sig_entries),
    }
    objects.update(extra_objects or {})
    data = assemble(objects)
    return patch_byte_range(data, contents, byte_range) if patch else data


def open_bytes(data, **kwargs):
    return PDFDocument(io.BytesIO(data), **kwargs)


def signatures_of(data, **kwargs):
    return open_bytes(data, **kwargs).signatures


class SampleTests(unittest.TestCase):

    def test_sample_file(self):
        with PDFDocument(SAMPLE) as doc:
            signatures = doc.signatures
        self.assertEqual(len(signatures), 1)
        sig = signatures[0]
        self.assertIsInstance(sig, Signature)
        self.assertEqual(sig.field_name, "Treasurer")
        self.assertEqual(sig.filter, "Adobe.PPKLite")
        self.assertEqual(sig.sub_filter, "adbe.pkcs7.detached")
        self.assertEqual(sig.name, "Marit Oakhaven")
        self.assertEqual(sig.reason, "I approve this agreement")
        self.assertEqual(sig.location, "Harbourlight garden shed")
        self.assertEqual(sig.contact_info, "treasurer@example.org")
        self.assertEqual(sig.signing_time_raw, "D:20240312101500+01'00'")
        self.assertEqual(
            sig.signing_time,
            datetime.datetime(2024, 3, 12, 10, 15, tzinfo=datetime.timezone(datetime.timedelta(hours=1))))
        self.assertFalse(sig.is_doc_timestamp)
        self.assertTrue(sig.byte_range_valid)
        self.assertTrue(sig.covers_whole_file)
        self.assertEqual(sig.trailing_bytes, 0)
        self.assertEqual(sig.signed_length, os.path.getsize(SAMPLE))
        self.assertEqual(len(sig.byte_range), 4)
        self.assertTrue(sig.has_certificate)
        self.assertEqual(len(sig.certificates), 1)
        self.assertEqual(sig.contents[0], 0x30)
        self.assertEqual(len(sig.contents), len(_trim_padding(sig.contents)))

    def test_closed_document(self):
        doc = PDFDocument(SAMPLE)
        doc.close()
        with self.assertRaises(NavigationException):
            doc.signatures

    def test_a_new_list_each_time(self):
        with PDFDocument(SAMPLE) as doc:
            first = doc.signatures
            first.clear()
            self.assertEqual(len(doc.signatures), 1)

    def test_mmap_input(self):
        with PDFDocument(SAMPLE, use_mmap=True) as doc:
            self.assertTrue(doc.signatures[0].covers_whole_file)

    def test_documents_without_signatures(self):
        for name in ("annotated-garden-notice.pdf", "library-annual-report.pdf"):
            path = os.path.join(os.path.dirname(SAMPLE), name)
            with PDFDocument(path) as doc:
                self.assertEqual(doc.signatures, [])


class SignatureValueTests(unittest.TestCase):

    def test_read_only_and_comparable(self):
        sig = signatures_of(signed_file())[0]
        with self.assertRaises(AttributeError):
            sig.name = "x"
        with self.assertRaises(AttributeError):
            del sig.name
        self.assertEqual(sig, signatures_of(signed_file())[0])
        self.assertNotEqual(sig, "text")
        self.assertEqual(len({sig, signatures_of(signed_file())[0]}), 1)
        self.assertIn("Signature(field_name='Sig1'", repr(sig))
        self.assertNotEqual(sig, Signature())
        self.assertFalse(Signature().has_certificate)

    def test_unicode_and_hex_strings(self):
        data = signed_file(
            b"/Name <FEFF041C0430044004380442> /Reason (caf\\351) /Location <48656C6C6F> "
            b"/ContactInfo (a@example.org)")
        sig = signatures_of(data)[0]
        self.assertEqual(sig.name, u"Марит")
        self.assertEqual(sig.reason, u"café")
        self.assertEqual(sig.location, "Hello")
        self.assertEqual(sig.contact_info, "a@example.org")

    def test_missing_optional_entries(self):
        sig = signatures_of(signed_file())[0]
        for attribute in ("name", "reason", "location", "contact_info", "signing_time", "signing_time_raw"):
            self.assertIsNone(getattr(sig, attribute), attribute)

    def test_wrong_types_are_ignored(self):
        data = signed_file(b"/Name 12 /Reason /Oops /Location [1] /ContactInfo << >> /M 5 /Cert 7")
        sig = signatures_of(data)[0]
        for attribute in ("name", "reason", "location", "contact_info", "signing_time_raw"):
            self.assertIsNone(getattr(sig, attribute), attribute)

    def test_signing_time_variants(self):
        sig = signatures_of(signed_file(b"/M (D:20240312101500Z)"))[0]
        self.assertEqual(sig.signing_time.utcoffset(), datetime.timedelta(0))
        sig = signatures_of(signed_file(b"/M (D:20240312)"))[0]
        self.assertEqual(sig.signing_time, datetime.datetime(2024, 3, 12))
        sig = signatures_of(signed_file(b"/M (yesterday around noon)"))[0]
        self.assertIsNone(sig.signing_time)
        self.assertEqual(sig.signing_time_raw, "yesterday around noon")

    def test_filter_names_must_be_names(self):
        sig = signatures_of(signed_file(sub_filter=b"(adbe.pkcs7.detached)"))[0]
        self.assertIsNone(sig.sub_filter)
        self.assertEqual(sig.filter, "Adobe.PPKLite")

    def test_document_timestamp(self):
        sig = signatures_of(signed_file(sig_type=b"/Type /DocTimeStamp", sub_filter=b"/ETSI.RFC3161"))[0]
        self.assertTrue(sig.is_doc_timestamp)
        sig = signatures_of(signed_file(sig_type=b"/Type /Sig", sub_filter=b"/ETSI.RFC3161"))[0]
        self.assertTrue(sig.is_doc_timestamp)
        sig = signatures_of(signed_file(sig_type=b"/Type /DocTimeStamp"))[0]
        self.assertTrue(sig.is_doc_timestamp)
        self.assertFalse(signatures_of(signed_file())[0].is_doc_timestamp)


class ContentsTests(unittest.TestCase):

    def test_padding_is_removed_exactly(self):
        value = cms((b"a", b"b"))
        self.assertEqual(signatures_of(signed_file(value=value))[0].contents, value)

    def test_trailing_zero_of_the_structure_is_kept(self):
        value = der(0x30, der(0x04, b"\x01\x00"))   # the structure itself ends with 00
        self.assertEqual(signatures_of(signed_file(value=value))[0].contents, value)

    def test_non_zero_bytes_after_the_structure_are_kept(self):
        self.assertEqual(_trim_padding(b"\x30\x00JUNK\x00"), b"\x30\x00JUNK")
        self.assertEqual(_trim_padding(b"\x30\x00\x00\x00"), b"\x30\x00")

    def test_not_a_der_structure_loses_trailing_zeros(self):
        self.assertEqual(_trim_padding(b"\x04\x03abc\x00\x00"), b"\x04\x03abc")
        self.assertEqual(_trim_padding(b"\x30\x05ab\x00\x00"), b"\x30\x05ab")
        self.assertEqual(_trim_padding(b"\x00\x00\x00"), b"")
        self.assertEqual(_trim_padding(b""), b"")

    def test_empty_contents(self):
        sig = signatures_of(signed_file(contents=b"<>"))[0]
        self.assertEqual(sig.contents, b"")

    def test_missing_contents(self):
        sig = signatures_of(signed_file().replace(b"/Contents", b"/Contentz"))[0]
        self.assertIsNone(sig.contents)
        self.assertFalse(sig.byte_range_valid)
        self.assertEqual(sig.certificates, ())

    def test_contents_of_the_wrong_type(self):
        self.assertIsNone(signatures_of(signed_file(contents=b"42"))[0].contents)

    def test_odd_number_of_digits(self):
        sig = signatures_of(signed_file(contents=b"<3082F>"))[0]
        self.assertEqual(sig.contents[:2], b"\x30\x82")

    def test_literal_string_contents(self):
        sig = signatures_of(signed_file(contents=b"(\\060\\003abc\\000\\000)"))[0]
        self.assertEqual(sig.contents, b"\x30\x03abc")
        self.assertFalse(sig.byte_range_valid)
        self.assertFalse(sig.covers_whole_file)

    def test_lowercase_hex_and_whitespace_inside_the_string(self):
        value = cms()
        digits = (value + b"\x00" * 64).hex().encode("ascii")
        half = len(digits) // 2
        contents = b"<" + digits[:half] + b"\n " + digits[half:] + b">"
        sig = signatures_of(signed_file(contents=contents))[0]
        self.assertEqual(sig.contents, value)
        self.assertTrue(sig.byte_range_valid)
        self.assertTrue(sig.covers_whole_file)


class CertificateTests(unittest.TestCase):

    def test_certificates_of_the_cms(self):
        sig = signatures_of(signed_file(value=cms((b"alpha", b"beta"))))[0]
        self.assertEqual(sig.certificates, (certificate(b"alpha"), certificate(b"beta")))
        self.assertTrue(sig.has_certificate)

    def test_no_certificate_set(self):
        sig = signatures_of(signed_file(value=cms(with_certificates=False)))[0]
        self.assertEqual(sig.certificates, ())
        self.assertFalse(sig.has_certificate)

    def test_cert_entry_string_and_array(self):
        extra = b"/Cert <%s>" % certificate(b"entry").hex().encode("ascii")
        sig = signatures_of(signed_file(extra, value=cms(with_certificates=False)))[0]
        self.assertEqual(sig.certificates, (certificate(b"entry"),))
        extra = b"/Cert [<%s> (xy) <%s>]" % (
            certificate(b"one").hex().encode("ascii"), certificate(b"alpha").hex().encode("ascii"))
        sig = signatures_of(signed_file(extra, value=cms((b"alpha",))))[0]
        self.assertEqual(sig.certificates, (certificate(b"alpha"), certificate(b"one"), b"xy"))

    def test_malformed_cms_gives_no_certificates(self):
        good = cms((b"alpha",))
        for blob in (
            b"", b"\x30", b"\x30\x80\x00\x00", b"\x04\x02ab", good[:20], good[:-3],
            cms(signed_data_tag=0x31), b"\x30\x03\x06\x01\x2a",
            b"\x30\x84\xff\xff\xff\xff\x00", b"\x1f\x30\x00",
            der(0x30, der(0x06, b"\x2a") + der(0xA0, der(0x30, b"\x02\x01"))),
        ):
            self.assertEqual(_cms_certificates(blob), [], blob)

    def test_padding_after_the_structure_is_ignored(self):
        self.assertEqual(_cms_certificates(cms((b"alpha",)) + b"\x00" * 8), [certificate(b"alpha")])

    def test_non_certificate_elements_of_the_set_are_skipped(self):
        blob = cms((b"alpha", b"beta"), extra_elements=[der(0xA1, b"abc")])
        self.assertEqual(_cms_certificates(blob), [certificate(b"alpha"), certificate(b"beta")])


class IndefiniteLengthTests(unittest.TestCase):

    def test_certificates_of_an_indefinite_cms(self):
        blob = cms_ber((b"alpha", b"beta"))
        self.assertEqual(blob[:2], b"\x30\x80")
        self.assertEqual(_cms_certificates(blob), [certificate(b"alpha"), certificate(b"beta")])

    def test_definite_set_inside_indefinite_containers(self):
        blob = cms_ber((b"alpha",), indefinite_set=False)
        self.assertEqual(_cms_certificates(blob), [certificate(b"alpha")])

    def test_segmented_octet_string_content(self):
        blob = cms_ber((b"alpha", b"beta"), segmented=True)
        self.assertEqual(_cms_certificates(blob), [certificate(b"alpha"), certificate(b"beta")])

    def test_certificates_returned_are_definite_and_identical_to_der(self):
        for certs in ((b"alpha",), (b"a" * 200, b"b" * 300)):
            for found in (_cms_certificates(cms_ber(certs)), _cms_certificates(cms(certs))):
                self.assertEqual(found, [certificate(c) for c in certs])
                for item in found:
                    self.assertNotEqual(item[1:2], b"\x80")

    def test_certificate_with_indefinite_length_is_skipped(self):
        blob = cms_ber((b"alpha", b"beta"), indefinite_certificates=True)
        self.assertEqual(_cms_certificates(blob), [])
        mixed = cms_ber((b"alpha",))
        self.assertEqual(_cms_certificates(mixed), [certificate(b"alpha")])

    def test_mixed_certificates_keep_only_the_definite_ones(self):
        blob = ber(0xA0, certificate(b"one"), ber(0x30, der(0x0C, b"two")), certificate(b"three"))
        wrapper = cms_ber(())
        wrapper = wrapper.replace(ber(0xA0), blob, 1)
        self.assertEqual(_cms_certificates(wrapper), [certificate(b"one"), certificate(b"three")])

    def test_padding_is_trimmed_after_the_end_of_contents(self):
        blob = cms_ber((b"alpha",))
        self.assertEqual(_trim_padding(blob + b"\x00" * 40), blob)
        self.assertEqual(_trim_padding(blob), blob)
        self.assertEqual(_cms_certificates(blob + b"\x00" * 40), [certificate(b"alpha")])

    def test_non_zero_bytes_after_the_end_are_kept(self):
        blob = cms_ber((b"alpha",))
        self.assertEqual(_trim_padding(blob + b"JUNK\x00\x00"), blob + b"JUNK")

    def test_end_of_contents_zeros_are_part_of_the_structure(self):
        # the structure ends with 00 00; only the padding after it goes
        self.assertEqual(_trim_padding(b"\x30\x80\x00\x00" + b"\x00" * 6), b"\x30\x80\x00\x00")

    def test_truncated_indefinite_blobs(self):
        blob = cms_ber((b"alpha",))
        for cut in range(len(blob)):
            self.assertEqual(_cms_certificates(blob[:cut]), [], cut)

    def test_truncated_blob_only_loses_trailing_zeros(self):
        blob = cms_ber((b"alpha",))
        self.assertEqual(_trim_padding(blob[:-2]), blob[:-2].rstrip(b"\x00"))

    def test_missing_end_of_contents(self):
        blob = cms_ber((b"alpha",))
        self.assertEqual(_cms_certificates(blob[:-2]), [])
        # an inner end-of-contents octets pair missing
        tail = ber(0x31) + b"\x00\x00" * 3
        self.assertTrue(blob.endswith(tail))
        for broken in (blob[:-4], blob[:-len(tail)] + ber(0x31) + b"\x00\x00" * 2):
            self.assertEqual(_cms_certificates(broken), [])

    def test_missing_end_of_contents_before_padding_is_ambiguous(self):
        # the padding zeros read as the missing end-of-contents octets; the
        # certificates before them are still found and nothing raises
        blob = cms_ber((b"alpha",))
        found = _cms_certificates(blob[:-2] + b"\x00" * 16)
        self.assertIn(found, ([], [certificate(b"alpha")]))

    def test_indefinite_length_on_a_primitive_is_rejected(self):
        blob = b"\x30\x80\x04\x80\x00\x00\x00\x00"
        self.assertEqual(_cms_certificates(blob), [])
        self.assertEqual(_trim_padding(blob + b"\x00"), b"\x30\x80\x04\x80")

    def test_absurd_depth_is_bounded(self):
        depth = 5000
        blob = b"\x30\x80" * depth + b"\x00\x00" * depth
        self.assertEqual(_cms_certificates(blob), [])
        self.assertEqual(_trim_padding(blob + b"\x00" * 4), blob.rstrip(b"\x00"))
        shallow = b"\x30\x80" * 8 + b"\x00\x00" * 8
        self.assertEqual(_trim_padding(shallow + b"\x00" * 4), shallow)

    def test_absurd_lengths_are_bounded(self):
        for blob in (b"\x30\x84\xff\xff\xff\xff", b"\x30\x85\x01\x00\x00\x00\x00",
                     b"\x30\x80" + b"\x30\x84\x7f\xff\xff\xff" + b"\x00" * 8):
            self.assertEqual(_cms_certificates(blob), [])

    def test_many_children_are_bounded(self):
        blob = b"\x30\x80" + b"\x05\x00" * 200000 + b"\x00\x00"
        self.assertEqual(_cms_certificates(blob), [])
        self.assertEqual(_trim_padding(blob + b"\x00"), blob.rstrip(b"\x00"))

    def test_oversized_blob_is_not_read(self):
        blob = b"\x30\x80" + b"\x00" * (16 * 1024 * 1024)
        self.assertEqual(_cms_certificates(blob), [])
        self.assertEqual(_trim_padding(blob), b"\x30\x80")

    def test_definite_input_is_unchanged(self):
        blob = cms((b"alpha", b"beta"))
        self.assertEqual(_trim_padding(blob + b"\x00" * 9), blob)
        self.assertEqual(_cms_certificates(blob), [certificate(b"alpha"), certificate(b"beta")])

    def test_pdf_level(self):
        value = cms_ber((b"alpha", b"beta"), segmented=True)
        sig = signatures_of(signed_file(value=value, size=len(value) + 64))[0]
        self.assertEqual(sig.contents, value)
        self.assertEqual(sig.certificates, (certificate(b"alpha"), certificate(b"beta")))
        self.assertTrue(sig.has_certificate)
        self.assertTrue(sig.byte_range_valid)
        self.assertTrue(sig.covers_whole_file)

    def test_pdf_level_never_raises_on_damaged_blobs(self):
        value = cms_ber((b"alpha",))
        for blob in (value[:30], b"\x30\x80" * 200, b"\x30\x80"):
            sig = signatures_of(signed_file(value=blob, size=len(blob) + 16))[0]
            self.assertEqual(sig.certificates, ())
        signatures_of(signed_file(value=value[:-2], size=len(value) + 16))


class ByteRangeTests(unittest.TestCase):

    def check(self, data, valid, covers=False, trailing=None, signed_length=None):
        sig = signatures_of(data)[0]
        self.assertEqual(sig.byte_range_valid, valid)
        self.assertEqual(sig.covers_whole_file, covers)
        self.assertEqual(sig.trailing_bytes, trailing)
        self.assertEqual(sig.signed_length, signed_length)
        return sig

    def test_whole_file(self):
        data = signed_file()
        self.check(data, True, True, 0, len(data))

    def test_incremental_update_after_signing(self):
        data = signed_file()
        tail = b"% appended after signing\n"
        sig = self.check(data + tail, True, False, len(tail), len(data))
        self.assertEqual(sig.signed_length, sig.byte_range[2] + sig.byte_range[3])

    def test_a_range_that_does_not_start_at_zero_is_valid_but_not_the_whole_file(self):
        first, first_length, second, second_length = signatures_of(signed_file())[0].byte_range
        data = signed_file(byte_range=(2, first_length - 2, second, second_length))
        sig = self.check(data, True, False, 0, len(data))
        self.assertEqual(sig.byte_range[0], 2)

    def test_gap_that_moves_off_the_contents(self):
        first, first_length, second, second_length = signatures_of(signed_file())[0].byte_range
        for numbers in ((0, first_length - 2, second, second_length),
                        (0, first_length + 4, second, second_length),
                        (0, first_length, second + 4, second_length - 4),
                        (0, first_length - 1, second + 1, second_length - 1),
                        (0, first_length, second - 1, second_length + 1)):
            self.check(signed_file(byte_range=numbers), False)

    def test_numbers_outside_the_file(self):
        n = len(signed_file())
        for numbers in ((0, 10, 20, n), (0, 10, n, 5), (0, n + 1, n + 2, 1), (0, 5, 3, 1),
                        (0, 10, 12, 0), (0, 0, 0, 0), (0, -5, 20, 30), (-3, 5, 20, 30)):
            self.check(signed_file(byte_range=numbers), False)

    def test_oversized_gap_is_not_read(self):
        from . import signatures
        data = signed_file()
        old = signatures._MAX_CONTENTS_GAP
        signatures._MAX_CONTENTS_GAP = 10
        try:
            self.assertFalse(signatures_of(data)[0].byte_range_valid)
        finally:
            signatures._MAX_CONTENTS_GAP = old

    def test_missing_wrong_length_and_wrong_types(self):
        data = signed_file()
        sig_numbers = signatures_of(data)[0].byte_range
        sig = signatures_of(data.replace(b"/ByteRange", b"/ByteRangx"))[0]
        self.assertEqual(sig.byte_range, ())
        self.assertFalse(sig.byte_range_valid)
        old = PLACEHOLDER % sig_numbers
        for text in (b"[0 1 2]", b"[0 1 2 3 4 5]", b"[0 (a) 2 3]", b"[0 1.5 2 3]", b"[true 1 2 3]",
                     b"12", b"[]"):
            changed = data.replace(old, b"/ByteRange " + text.ljust(len(old) - 11))
            sig = signatures_of(changed)[0]
            self.assertFalse(sig.byte_range_valid, text)
            self.assertIsNone(sig.signed_length, text)

    def test_indirect_numbers(self):
        data = signed_file(extra_objects={6: b"0"})
        first, first_length, second, second_length = signatures_of(data)[0].byte_range
        old = PLACEHOLDER % (first, first_length, second, second_length)
        new = (b"/ByteRange [6 0 R %d %d %d]" % (first_length, second, second_length)).ljust(len(old))
        sig = signatures_of(data.replace(old, new))[0]
        self.assertEqual(sig.byte_range, (0, first_length, second, second_length))
        self.assertTrue(sig.covers_whole_file)

class DiscoveryTests(unittest.TestCase):

    def test_unsigned_field_is_not_reported(self):
        self.assertEqual(signatures_of(signed_file(field=b"/FT /Sig /T (Sig1)")), [])

    def test_no_acroform(self):
        self.assertEqual(signatures_of(signed_file(acro_form=b"")), [])

    def test_acroform_and_fields_of_the_wrong_type(self):
        for form in (b"/AcroForm 5", b"/AcroForm [1]", b"/AcroForm << /Fields 5 >>",
                     b"/AcroForm << /Fields (x) >>", b"/AcroForm << >>", b"/AcroForm 99 0 R",
                     b"/AcroForm << /Fields [1 2 (x) null 99 0 R] >>"):
            self.assertEqual(signatures_of(signed_file(acro_form=form)), [], form)

    def test_indirect_acroform_and_fields(self):
        data = signed_file(acro_form=b"/AcroForm 6 0 R", extra_objects={
            6: b"<< /Fields 7 0 R >>", 7: b"[4 0 R]"})
        self.assertEqual(signatures_of(data)[0].field_name, "Sig1")

    def test_value_that_is_not_a_dictionary(self):
        for value in (b"5", b"(text)", b"[1 2]", b"99 0 R"):
            data = signed_file(field=b"/FT /Sig /T (Sig1) /V " + value)
            self.assertEqual(signatures_of(data), [], value)

    def test_direct_signature_dictionary(self):
        data = signed_file(acro_form=b"/AcroForm << /Fields [6 0 R] >>", extra_objects={
            6: b"<< /FT /Sig /T (Direct) /V << /Type /Sig /Reason (inline) "
               b"/ByteRange [0 1 2 3] /Contents <00> >> >>"})
        sigs = signatures_of(data)
        self.assertEqual([s.field_name for s in sigs], ["Direct"])
        self.assertEqual(sigs[0].reason, "inline")
        self.assertFalse(sigs[0].byte_range_valid)

    def test_signature_dictionary_without_type_or_field_type(self):
        data = signed_file(sig_type=b"", field=b"/T (Sig1) /V 5 0 R")
        self.assertEqual(len(signatures_of(data)), 1)
        # no /Type, no /ByteRange, no /FT: not a signature
        self.assertEqual(signatures_of(data.replace(b"/ByteRange", b"/ByteRangx")), [])

    def test_non_signature_field_with_a_dictionary_value(self):
        data = signed_file(sig_type=b"/Type /Other", field=b"/FT /Tx /T (Sig1) /V 5 0 R")
        self.assertEqual(signatures_of(data.replace(b"/ByteRange", b"/ByteRangx")), [])

    def test_hierarchy_names_and_inherited_field_type(self):
        data = signed_file(
            sig_type=b"/Type /Other", acro_form=b"/AcroForm << /Fields [6 0 R] >>",
            extra_objects={
                6: b"<< /T (form) /FT /Sig /Kids [7 0 R 99 0 R] >>",
                7: b"<< /T (page1) /Parent 6 0 R /Kids [8 0 R 9 0 R] >>",
                8: b"<< /T (second) /Parent 7 0 R /V 5 0 R >>",
                9: b"<< /Parent 7 0 R /Subtype /Widget >>",
            }).replace(b"/ByteRange", b"/ByteRangx")
        self.assertEqual([s.field_name for s in signatures_of(data)], ["form.page1.second"])

    def test_empty_field_type_name_inherits_from_the_parent(self):
        data = signed_file(
            sig_type=b"/Type /Other", acro_form=b"/AcroForm << /Fields [6 0 R] >>",
            extra_objects={6: b"<< /T (p) /FT /Sig /Kids [7 0 R] >>",
                           7: b"<< /T (c) /FT / /V 5 0 R >>"}).replace(b"/ByteRange", b"/ByteRangx")
        self.assertEqual([s.field_name for s in signatures_of(data)], ["p.c"])

    def test_order_follows_the_field_tree(self):
        extra = {}
        fields = []
        for number in range(6, 10):
            extra[number] = b"<< /FT /Sig /T (f%d) /V << /Type /Sig /Reason (r%d) >> >>" % (number, number)
            fields.append(b"%d 0 R" % number)
        data = signed_file(acro_form=b"/AcroForm << /Fields [%s] >>" % b" ".join(fields), extra_objects=extra)
        sigs = signatures_of(data)
        self.assertEqual([s.field_name for s in sigs], ["f6", "f7", "f8", "f9"])
        self.assertEqual([s.reason for s in sigs], ["r6", "r7", "r8", "r9"])

    def test_same_dictionary_in_two_fields_is_reported_once(self):
        data = signed_file(acro_form=b"/AcroForm << /Fields [4 0 R 6 0 R] >>", extra_objects={
            6: b"<< /FT /Sig /T (twin) /V 5 0 R >>"})
        self.assertEqual([s.field_name for s in signatures_of(data)], ["Sig1"])

    def test_kids_cycle(self):
        data = signed_file(acro_form=b"/AcroForm << /Fields [6 0 R 4 0 R] >>", extra_objects={
            6: b"<< /T (a) /Kids [7 0 R] >>", 7: b"<< /T (b) /Kids [6 0 R 7 0 R] >>"})
        self.assertEqual([s.field_name for s in signatures_of(data)], ["Sig1"])

    def test_deep_tree_is_cut_off(self):
        extra = {}
        depth = 80
        for number in range(6, 6 + depth):
            extra[number] = b"<< /T (n) /Kids [%d 0 R] >>" % (number + 1)
        extra[6 + depth] = b"<< /FT /Sig /T (leaf) /V 5 0 R >>"
        data = signed_file(acro_form=b"/AcroForm << /Fields [6 0 R] >>", extra_objects=extra)
        self.assertEqual(signatures_of(data), [])

    def test_node_limit(self):
        from . import signatures
        extra = dict((6 + n, b"<< /T (n%d) >>" % n) for n in range(20))
        refs = b" ".join(b"%d 0 R" % number for number in sorted(extra))
        data = signed_file(acro_form=b"/AcroForm << /Fields [%s 4 0 R] >>" % refs, extra_objects=extra)
        old = signatures._MAX_FIELD_NODES
        signatures._MAX_FIELD_NODES = 10
        try:
            with self.assertLogs("pdfreader.signatures", "WARNING"):
                self.assertEqual(signatures_of(data), [])
            # repeated references count against the same budget
            repeated = signed_file(
                acro_form=b"/AcroForm << /Fields [%s] >>" % (b"6 0 R " * 9 + b"4 0 R 4 0 R"),
                extra_objects={6: b"<< /T (n) >>"})
            with self.assertLogs("pdfreader.signatures", "WARNING"):
                self.assertEqual(len(signatures_of(repeated)), 1)
        finally:
            signatures._MAX_FIELD_NODES = old

    def test_perms_are_still_read_after_the_field_limit(self):
        from . import signatures
        extra = dict((6 + n, b"<< /T (n%d) >>" % n) for n in range(20))
        refs = b" ".join(b"%d 0 R" % number for number in sorted(extra))
        data = signed_file(acro_form=b"/AcroForm << /Fields [%s] >>" % refs, extra_objects=extra,
                           catalog_extra=b"/Perms << /DocMDP 5 0 R >>")
        old = signatures._MAX_FIELD_NODES
        signatures._MAX_FIELD_NODES = 10
        try:
            with self.assertLogs("pdfreader.signatures", "WARNING"):
                self.assertEqual(len(signatures_of(data)), 1)
        finally:
            signatures._MAX_FIELD_NODES = old

    def test_perms_entries(self):
        data = signed_file(
            acro_form=b"", catalog_extra=b"/Perms << /DocMDP 5 0 R /DocTimeStamp 6 0 R /UR3 7 0 R >>",
            extra_objects={
                6: b"<< /Type /DocTimeStamp /Filter /Adobe.PPKLite /SubFilter /ETSI.RFC3161 /Contents <00> >>",
                7: b"<< /Type /Sig /Reason (usage rights) >>",
            })
        sigs = signatures_of(data)
        self.assertEqual([s.field_name for s in sigs], [None, None])
        self.assertEqual([s.is_doc_timestamp for s in sigs], [False, True])

    def test_perms_entry_that_is_also_a_field_is_reported_once(self):
        data = signed_file(catalog_extra=b"/Perms << /DocMDP 5 0 R >>")
        self.assertEqual([s.field_name for s in signatures_of(data)], ["Sig1"])

    def test_perms_of_the_wrong_type(self):
        for perms in (b"5", b"[1]", b"<< /DocMDP 5 /DocTimeStamp (x) >>", b"<< /DocMDP 99 0 R >>"):
            data = signed_file(acro_form=b"", catalog_extra=b"/Perms " + perms)
            self.assertEqual(signatures_of(data), [], perms)

    def test_a_damaged_field_object_is_skipped(self):
        data = signed_file(acro_form=b"/AcroForm << /Fields [6 0 R 4 0 R] >>", extra_objects={
            6: b"<< /T (broken) /V <<<< >>"})
        self.assertEqual([s.field_name for s in signatures_of(data)], ["Sig1"])

    def test_empty_and_encoded_partial_names(self):
        data = signed_file(field=b"/FT /Sig /T () /V 5 0 R")
        self.assertIsNone(signatures_of(data)[0].field_name)
        data = signed_file(field=b"/FT /Sig /T <FEFF00410042> /V 5 0 R")
        self.assertEqual(signatures_of(data)[0].field_name, "AB")


class EncryptedTests(unittest.TestCase):
    """Strings of the signature dictionary are decrypted, /Contents is not."""

    USER = prepare("user-word")
    OWNER = prepare("owner-word")

    def build(self):
        value = cms((b"alpha",))
        digits = (value + b"\x00" * 100).hex().upper().encode("ascii")
        encrypt = encrypt_dictionary_text(make_encryption_values(self.USER, self.OWNER)).encode("ascii")

        def secret(number, text):
            return b"<" + encrypt_data(number, text).hex().encode("ascii") + b">"

        objects = {
            1: b"<< /Type /Catalog /Pages 2 0 R /AcroForm << /Fields [4 0 R] >> >>",
            2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] >>",
            4: b"<< /FT /Sig /T " + secret(4, b"Sig1") + b" /V 5 0 R >>",
            5: b"<< /Type /Sig /Filter /Adobe.PPKLite /SubFilter /adbe.pkcs7.detached " +
               PLACEHOLDER % (0, 0, 0, 0) + b" /Contents <" + digits + b"> /Name " +
               secret(5, b"Encrypted Signer") + b" /Reason " + secret(5, b"Because") +
               b" /M " + secret(5, b"D:20240312101500Z") + b" /Cert " +
               secret(5, certificate(b"enc-cert")) + b" >>",
            6: encrypt,
        }
        file_id = FILE_ID.hex().encode("ascii")
        data = assemble(objects, trailer_extra=b"/Encrypt 6 0 R /ID [<%s> <%s>]" % (file_id, file_id),
                        header=b"%PDF-2.0\n")
        return patch_byte_range(data, b"<" + digits + b">")

    def test_encrypted_document(self):
        for password in ("user-word", "owner-word"):
            sig = signatures_of(self.build(), password=password)[0]
            self.assertEqual(sig.field_name, "Sig1")
            self.assertEqual(sig.name, "Encrypted Signer")
            self.assertEqual(sig.reason, "Because")
            self.assertEqual(sig.signing_time.utcoffset(), datetime.timedelta(0))
            self.assertEqual(sig.signing_time.hour, 10)
            self.assertEqual(sig.certificates, (certificate(b"alpha"), certificate(b"enc-cert")))
            self.assertTrue(sig.byte_range_valid)
            self.assertTrue(sig.covers_whole_file)
            self.assertEqual(sig.contents, cms((b"alpha",)))


class QuietTests(unittest.TestCase):

    def test_logging_is_quiet_for_a_normal_file(self):
        logger = logging.getLogger("pdfreader.signatures")
        records = []

        class Collect(logging.Handler):
            def emit(self, record):
                records.append(record)

        handler = Collect()
        logger.addHandler(handler)
        try:
            signatures_of(signed_file())
        finally:
            logger.removeHandler(handler)
        self.assertEqual(records, [])


if __name__ == "__main__":
    unittest.main()
