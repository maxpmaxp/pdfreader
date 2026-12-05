"""Encrypted files written by other producers: value types, defaults and Crypt filters."""
import hashlib
import io
import struct
import unittest

from . import PDFDocument, SimplePDFViewer
from .exceptions import EncryptionException
from .securityhandler import (
    StandardSecurityHandler,
    StandardSecurityHandlerV4,
    security_handler_factory,
)
from .test_encrypted_sample import _aesv3_dictionary, pkcs7_encrypt
from .types.native import Dictionary, HexString, IndirectObject, IndirectReference, Stream, String

FILE_ID = bytes(bytearray(range(16)))


def _rc4_dictionary_with(revision, length, docid, p):
    """/Encrypt values of an RC4 file with the given file identifier and permissions."""
    handler = object.__new__(StandardSecurityHandler)
    handler.docid = docid
    handler.r = revision
    handler.p = p
    handler.o = bytes(bytearray(range(32)))
    handler.length = length
    handler.encrypt_metadata = True
    key = handler.compute_encryption_key(b"qwerty")
    return {
        "V": revision, "R": revision, "P": p, "Length": length,
        "O": handler.o, "U": handler.compute_u(key),
    }


def _v4_dictionary(cf=None, stmf=None, strf=None, method="V2"):
    """/Encrypt values of a revision 4 file; the user password is empty."""
    handler = object.__new__(StandardSecurityHandlerV4)
    handler.docid = FILE_ID
    handler.r = 4
    handler.p = -4
    handler.o = bytes(bytearray(range(32)))
    handler.length = 128
    handler.encrypt_metadata = True
    key = handler.compute_encryption_key(b"")
    encrypt = {
        "V": 4, "R": 4, "P": -4, "Length": 128,
        "O": handler.o, "U": handler.compute_u(key),
        "CF": cf if cf is not None else {"StdCF": {"CFM": method}},
    }
    if stmf is not None:
        encrypt["StmF"] = stmf
    if strf is not None:
        encrypt["StrF"] = strf
    return encrypt, key


class FileIdentifierTests(unittest.TestCase):

    def open_with(self, docid, expected_docid):
        encrypt = _rc4_dictionary_with(3, 128, expected_docid, -4)
        handler = security_handler_factory(docid, encrypt, b"qwerty")
        self.assertEqual(handler.docid, expected_docid)
        return handler

    def test_literal_string_identifier(self):
        self.open_with([String(FILE_ID), String(FILE_ID)], FILE_ID)

    def test_hex_string_identifier(self):
        self.open_with([HexString(FILE_ID.hex())], FILE_ID)

    def test_missing_or_empty_identifier_is_empty_bytes(self):
        for docid in (None, [], [String(b"")], [HexString("")]):
            with self.subTest(docid=docid):
                self.open_with(docid, b"")


class PermissionsTests(unittest.TestCase):

    def test_unsigned_permissions_give_the_same_key_as_signed(self):
        for revision, length in ((2, 40), (3, 128)):
            signed = _rc4_dictionary_with(revision, length, FILE_ID, -4)
            unsigned = dict(signed, P=4294967292)
            expected = security_handler_factory([String(FILE_ID)], signed, b"qwerty")
            handler = security_handler_factory([String(FILE_ID)], unsigned, b"qwerty")
            self.assertEqual(handler.key, expected.key)
            self.assertTrue(handler.is_printable())


class AESV3DictionaryTests(unittest.TestCase):
    FILE_KEY = bytes(bytearray(range(32)))

    def key_of(self, encrypt):
        return security_handler_factory([String(b"")], encrypt, b"qwerty").key

    def test_oe_and_ue_as_hex_strings(self):
        encrypt = _aesv3_dictionary()
        for name in ("O", "U", "OE", "UE"):
            encrypt[name] = HexString(encrypt[name].hex())
        self.assertEqual(self.key_of(encrypt), self.FILE_KEY)

    def test_o_and_u_longer_than_48_bytes(self):
        encrypt = _aesv3_dictionary()
        encrypt["O"] += b"\xaa" * 79
        encrypt["U"] += b"\xbb" * 79
        self.assertEqual(self.key_of(encrypt), self.FILE_KEY)
        encrypt["U"] = HexString(encrypt["U"].hex())
        self.assertEqual(self.key_of(encrypt), self.FILE_KEY)


class CryptFilterDefaultsTests(unittest.TestCase):

    def decrypt_stream(self, handler, data=b"clear text bytes"):
        stream = Stream(Dictionary(Length=len(data)), data)
        return handler.decrypt(IndirectObject(5, 0, stream)).val.stream

    def test_missing_stmf_and_strf_mean_identity(self):
        encrypt, _ = _v4_dictionary(cf={})
        handler = security_handler_factory([String(FILE_ID)], encrypt, b"")
        self.assertEqual(self.decrypt_stream(handler), b"clear text bytes")
        res = handler.decrypt(IndirectObject(5, 0, String(b"clear string")))
        self.assertEqual(res, b"clear string")

    def test_missing_cf_dictionary_means_identity(self):
        encrypt, _ = _v4_dictionary()
        del encrypt["CF"]
        handler = security_handler_factory([String(FILE_ID)], encrypt, b"")
        self.assertEqual(self.decrypt_stream(handler), b"clear text bytes")

    def test_cfm_none_does_not_decrypt(self):
        encrypt, _ = _v4_dictionary(method="None", stmf="StdCF", strf="StdCF")
        handler = security_handler_factory([String(FILE_ID)], encrypt, b"")
        self.assertEqual(self.decrypt_stream(handler), b"clear text bytes")
        res = handler.decrypt(IndirectObject(5, 0, String(b"clear string")))
        self.assertEqual(res, b"clear string")

    def test_unknown_method_is_still_rejected(self):
        encrypt, _ = _v4_dictionary(method="Bogus", stmf="StdCF", strf="StdCF")
        with self.assertRaises(EncryptionException):
            security_handler_factory([String(FILE_ID)], encrypt, b"")


CONTENT = b"BT /F1 12 Tf (Clear) Tj ET"
SECRET = b"secret stream data"


def _build_encrypted_pdf(encrypt, key, encryptor):
    """Revision 4 file with a clear (Crypt Identity) page content and one encrypted stream."""

    def stream(num, extra, body):
        return ("<< %s /Length %d >>\nstream\n" % (extra, len(body))).encode("ascii") + body + b"\nendstream"

    encrypt_dict = (
        "<< /Filter /Standard /V 4 /R 4 /Length 128 /P -4 "
        "/CF << /StdCF << /CFM /%s /AuthEvent /DocOpen /Length 16 >> >> /StmF /StdCF /StrF /StdCF "
        "/O <%s> /U <%s> >>" % (encrypt["CF"]["StdCF"]["CFM"], encrypt["O"].hex(), encrypt["U"].hex())
    ).encode("ascii")
    objects = {
        1: b"<< /Type /Catalog /Pages 2 0 R >>",
        2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] /Contents 4 0 R "
           b"/Resources << /Font << /F1 5 0 R >> >> >>",
        4: stream(4, "/Filter [/Crypt] /DecodeParms [<< /Type /CryptFilterDecodeParms /Name /Identity >>]",
                  CONTENT),
        5: b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        6: stream(6, "", encryptor(6, 0, SECRET)),
        7: encrypt_dict,
    }
    out = bytearray(b"%PDF-1.6\n")
    offsets = {}
    for num in sorted(objects):
        offsets[num] = len(out)
        out += b"%d 0 obj\n" % num + objects[num] + b"\nendobj\n"
    xref_at = len(out)
    out += b"xref\n0 8\n0000000000 65535 f \n"
    for num in range(1, 8):
        out += b"%010d 00000 n \n" % offsets[num]
    out += (b"trailer\n<< /Size 8 /Root 1 0 R /Encrypt 7 0 R /ID [<%s> <%s>] >>\nstartxref\n%d\n%%%%EOF\n"
            % (FILE_ID.hex().encode("ascii"), FILE_ID.hex().encode("ascii"), xref_at))
    return bytes(out)


class CryptIdentityStreamTests(unittest.TestCase):
    """A stream whose /Crypt filter names Identity is stored in the clear."""

    def rc4_pdf(self):
        encrypt, key = _v4_dictionary(method="V2")
        handler = security_handler_factory([String(FILE_ID)], encrypt, b"")
        return _build_encrypted_pdf(encrypt, key, handler.decrypt_rc4)

    def aes_pdf(self):
        encrypt, key = _v4_dictionary(method="AESV2")
        handler = security_handler_factory([String(FILE_ID)], encrypt, b"")

        def encryptor(num, gen, data):
            object_key = handler.key + struct.pack("<L", num)[:3] + struct.pack("<L", gen)[:2] + b"sAlT"
            return pkcs7_encrypt(hashlib.md5(object_key).digest()[:16], b"\x05" * 16, data)

        return _build_encrypted_pdf(encrypt, key, encryptor)

    def check(self, data):
        doc = PDFDocument(io.BytesIO(data))
        self.assertEqual(doc.parser.locate_object(4, 0).stream, CONTENT)
        self.assertEqual(doc.parser.locate_object(6, 0).stream, SECRET)
        viewer = SimplePDFViewer(io.BytesIO(data))
        viewer.render()
        self.assertEqual("".join(viewer.canvas.strings), "Clear")

    def test_rc4_identity_stream_is_not_decrypted(self):
        self.check(self.rc4_pdf())

    def test_aes_identity_stream_is_not_decrypted(self):
        self.check(self.aes_pdf())

    def test_crypt_filter_passes_data_through(self):
        from .filters import apply_filter
        self.assertEqual(apply_filter("Crypt", b"data", {"Name": "Identity"}), b"data")

    def test_stream_filter_name(self):
        encrypt, _ = _v4_dictionary(method="V2", stmf="StdCF", strf="StdCF")
        handler = security_handler_factory([String(FILE_ID)], encrypt, b"")

        def name_of(**entries):
            return handler.stream_filter_name(Stream(Dictionary(Length=0, **entries), b""))

        self.assertEqual(name_of(), "StdCF")
        self.assertEqual(name_of(Filter="FlateDecode"), "StdCF")
        self.assertEqual(name_of(Filter=["Crypt"]), "Identity")
        self.assertEqual(name_of(Filter="Crypt", DecodeParms={"Name": "StdCF"}), "StdCF")
        self.assertEqual(name_of(Filter=["Crypt", "FlateDecode"], DecodeParms=[{"Name": "StdCF"}, None]), "StdCF")
        self.assertEqual(name_of(Filter=["Crypt"], DecodeParms=[{"Name": "Identity"}]), "Identity")
        self.assertEqual(name_of(Filter=["FlateDecode", "Crypt"], DecodeParms=[None, {}]), "Identity")
        self.assertEqual(name_of(Filter="Crypt", DecodeParms={"Name": None}), "Identity")
        # references are not resolved while a stream is read: decrypt with the default
        ref = IndirectReference(9, 0)
        self.assertEqual(name_of(Filter=["Crypt"], DecodeParms=ref), "StdCF")
        self.assertEqual(name_of(Filter=["Crypt"], DecodeParms=[ref]), "StdCF")
        self.assertEqual(name_of(Filter=ref, DecodeParms=[{"Name": "Identity"}]), "StdCF")


if __name__ == "__main__":
    unittest.main()
