"""Incremental updates that add, repeat, omit or change /Encrypt in a later trailer.

The last trailer wins (ISO 32000-1, 7.5.6): its /Encrypt dictionary protects the whole file.
"""
import io
import unittest

from . import PDFDocument
from .exceptions import InvalidPasswordError
from .securityhandler import security_handler_factory
from .test_encryption_interop import FILE_ID, _rc4_dictionary_with
from .types.native import IndirectReference, String

PASSWORD = b"qwerty"
SECRET_OLD = b"revision one stream"
SECRET_NEW = b"revision two stream"
ROOT = b"/Root 1 0 R"


def _stream(body):
    return ("<< /Length %d >>\nstream\n" % len(body)).encode("ascii") + body + b"\nendstream"


def _encrypt_dictionary(encrypt):
    return (
        "<< /Filter /Standard /V %d /R %d /Length %d /P %d /O <%s> /U <%s> >>"
        % (encrypt["V"], encrypt["R"], encrypt["Length"], encrypt["P"],
           encrypt["O"].hex(), encrypt["U"].hex())
    ).encode("ascii")


def _id_entry(docid):
    return b" /ID [<%s> <%s>]" % (docid.hex().encode("ascii"), docid.hex().encode("ascii"))


def _handler(p=-4, docid=FILE_ID):
    """RC4 128-bit handler of a file with the user password ``qwerty`` and permissions ``p``."""
    encrypt = _rc4_dictionary_with(3, 128, docid, p)
    return encrypt, security_handler_factory([String(docid)], encrypt, PASSWORD)


def _section(out, objects, trailer, prev=None):
    """Appends objects and a classic xref section with its trailer to ``out``; returns its offset."""
    offsets = {}
    for num in sorted(objects):
        offsets[num] = len(out)
        out += b"%d 0 obj\n" % num + objects[num] + b"\nendobj\n"
    xref_at = len(out)
    out += b"xref\n"
    if prev is None:
        out += b"0 1\n0000000000 65535 f \n"
    for num in sorted(objects):
        out += b"%d 1\n%010d 00000 n \n" % (num, offsets[num])
    entries = trailer + (b" /Prev %d" % prev if prev is not None else b"")
    out += b"trailer\n<< /Size 20 %s >>\nstartxref\n%d\n%%%%EOF\n" % (entries, xref_at)
    return xref_at


def _base_objects(secret):
    return {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] >>",
        4: _stream(secret),
    }


def encrypted_file_with(encrypt, docid=bytes(16)):
    """A small file protected by the given RC4 /Encrypt values (the stream is stored as is)."""
    out = bytearray(b"%PDF-1.6\n")
    objects = _base_objects(b"")
    objects[7] = _encrypt_dictionary(encrypt)
    _section(out, objects, ROOT + b" /Encrypt 7 0 R" + _id_entry(docid))
    return bytes(out)


def _document(data, password=PASSWORD):
    return PDFDocument(io.BytesIO(data), password=password)


def _stream_data(doc, num):
    return doc.parser.locate_object(num, 0).stream


class IncrementalEncryptTests(unittest.TestCase):
    ID = _id_entry(FILE_ID)

    def encrypted_revision(self, encrypt, handler):
        """Revision one: object 4 encrypted, /Encrypt in object 7. Returns (bytes, xref offset)."""
        out = bytearray(b"%PDF-1.6\n")
        objects = _base_objects(handler.decrypt_rc4(4, 0, SECRET_OLD))
        objects[7] = _encrypt_dictionary(encrypt)
        first = _section(out, objects, ROOT + b" /Encrypt 7 0 R" + self.ID)
        return out, first

    def test_update_trailer_repeats_encrypt(self):
        encrypt, handler = _handler()
        out, first = self.encrypted_revision(encrypt, handler)
        update = {5: _stream(handler.decrypt_rc4(5, 0, SECRET_NEW))}
        _section(out, update, ROOT + b" /Encrypt 7 0 R" + self.ID, prev=first)
        doc = _document(bytes(out))
        self.assertEqual(_stream_data(doc, 4), SECRET_OLD)
        self.assertEqual(_stream_data(doc, 5), SECRET_NEW)
        with self.assertRaises(InvalidPasswordError):
            _document(bytes(out), b"wrong")

    def test_update_trailer_without_encrypt_keeps_the_encryption(self):
        # encryption cannot be removed by an update: the entry is read as unchanged
        encrypt, handler = _handler()
        out, first = self.encrypted_revision(encrypt, handler)
        update = {5: _stream(handler.decrypt_rc4(5, 0, SECRET_NEW))}
        _section(out, update, ROOT, prev=first)
        data = bytes(out)
        doc = _document(data)
        self.assertEqual(doc.trailer.encrypt, IndirectReference(7, 0))
        # /ID is part of the file key: it is kept together with /Encrypt
        self.assertEqual(doc.trailer.id[0].upper(), FILE_ID.hex().upper())
        self.assertEqual(_stream_data(doc, 4), SECRET_OLD)
        self.assertEqual(_stream_data(doc, 5), SECRET_NEW)
        # the file is not readable without the password
        with self.assertRaises(InvalidPasswordError):
            _document(data, b"")

    def test_encrypt_added_by_an_update_applies_to_the_whole_file(self):
        # the last trailer wins; the specification has no per-revision encryption, so
        # objects of earlier revisions are decrypted with the new dictionary as well
        out = bytearray(b"%PDF-1.6\n")
        first = _section(out, _base_objects(SECRET_OLD), ROOT + self.ID)
        self.assertEqual(_stream_data(_document(bytes(out), b""), 4), SECRET_OLD)
        encrypt, handler = _handler()
        update = {5: _stream(handler.decrypt_rc4(5, 0, SECRET_NEW)), 7: _encrypt_dictionary(encrypt)}
        _section(out, update, ROOT + b" /Encrypt 7 0 R" + self.ID, prev=first)
        doc = _document(bytes(out))
        self.assertEqual(doc.trailer.encrypt, IndirectReference(7, 0))
        self.assertEqual(_stream_data(doc, 5), SECRET_NEW)
        self.assertEqual(_stream_data(doc, 4), handler.decrypt_rc4(4, 0, SECRET_OLD))
        with self.assertRaises(InvalidPasswordError):
            _document(bytes(out), b"")

    def test_encrypt_pointing_to_another_dictionary_wins(self):
        encrypt, handler = _handler()
        out, first = self.encrypted_revision(encrypt, handler)
        other_encrypt, other = _handler(p=-44)
        update = {5: _stream(other.decrypt_rc4(5, 0, SECRET_NEW)), 8: _encrypt_dictionary(other_encrypt)}
        _section(out, update, ROOT + b" /Encrypt 8 0 R" + self.ID, prev=first)
        doc = _document(bytes(out))
        self.assertEqual(doc.trailer.encrypt, IndirectReference(8, 0))
        self.assertEqual(doc.parser.security_handler.p, -44)
        self.assertEqual(_stream_data(doc, 5), SECRET_NEW)
        # earlier revisions are read with the new dictionary too
        self.assertEqual(_stream_data(doc, 4), other.decrypt_rc4(4, 0, handler.decrypt_rc4(4, 0, SECRET_OLD)))


if __name__ == "__main__":
    unittest.main()
