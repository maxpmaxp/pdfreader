"""Encrypted files written by other producers: value types, defaults and Crypt filters."""
import hashlib
import io
import logging
import struct
import unittest

from Crypto.Cipher import AES

from . import PDFDocument, SimplePDFViewer
from .exceptions import EncryptionException, InvalidPasswordError
from .securityhandler import (
    StandardSecurityHandler,
    StandardSecurityHandlerV4,
    password_candidates,
    saslprep,
    security_handler_factory,
)
from .test_encrypted_sample import _aesv3_dictionary, _rc4_dictionary, pkcs7_encrypt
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


class AesFramingTests(unittest.TestCase):
    """Empty and truncated AES data is read leniently; see ``_aes_cbc_decrypt``."""
    LOGGER = "pdfreader.securityhandler"

    def assertNoLogs(self, call):
        """Runs ``call`` and fails if it logs a warning; returns its result (3.6 has no assertNoLogs)."""
        logger = logging.getLogger(self.LOGGER)
        records = []

        class Collector(logging.Handler):
            def emit(self, record):
                records.append(record)

        collector = Collector(level=logging.WARNING)
        logger.addHandler(collector)
        try:
            result = call()
        finally:
            logger.removeHandler(collector)
        self.assertEqual(records, [])
        return result

    def handlers(self):
        encrypt, _ = _v4_dictionary(method="AESV2", stmf="StdCF", strf="StdCF")
        v4 = security_handler_factory([String(FILE_ID)], encrypt, b"")
        v5 = security_handler_factory([String(b"")], _aesv3_dictionary(), b"qwerty")

        def key_of(handler, num):
            if handler is v5:
                return handler.key
            object_key = handler.key + struct.pack("<L", num)[:3] + b"\x00\x00" + b"sAlT"
            return hashlib.md5(object_key).digest()

        return ((v4, key_of(v4, 5)), (v5, key_of(v5, 5)))

    def decrypt(self, handler, value):
        return handler.decrypt(IndirectObject(5, 0, value))

    def stream(self, handler, data):
        return handler.decrypt(IndirectObject(5, 0, Stream(Dictionary(Length=len(data)), data)))

    def test_zero_length_streams_and_strings_are_empty(self):
        for handler, _ in self.handlers():
            with self.subTest(handler=type(handler).__name__):
                self.assertEqual(self.stream(handler, b"").val.stream, b"")
                self.assertEqual(self.decrypt(handler, String(b"")), b"")
                self.assertEqual(self.decrypt(handler, HexString("")), b"")
                self.assertNoLogs(lambda: self.decrypt(handler, String(b"")))

    def test_data_shorter_than_the_iv_is_empty_with_a_warning(self):
        for handler, _ in self.handlers():
            for size in (1, 8, 15):
                with self.subTest(handler=type(handler).__name__, size=size):
                    with self.assertLogs(self.LOGGER, level="WARNING"):
                        res = self.stream(handler, b"\x07" * size)
                    self.assertEqual(res.val.stream, b"")
                    self.assertEqual(res.val.dictionary["Length"], 0)
                    with self.assertLogs(self.LOGGER, level="WARNING"):
                        self.assertEqual(self.decrypt(handler, String(b"\x07" * size)), b"")

    def test_iv_without_ciphertext_is_empty(self):
        for handler, _ in self.handlers():
            self.assertEqual(self.stream(handler, b"\x09" * 16).val.stream, b"")

    def test_partial_trailing_block_is_dropped_with_a_warning(self):
        plain = b"0123456789abcdef"
        for handler, key in self.handlers():
            data = pkcs7_encrypt(key, b"\x33" * 16, plain)
            for extra in (1, 7, 15):
                with self.subTest(handler=type(handler).__name__, extra=extra):
                    with self.assertLogs(self.LOGGER, level="WARNING"):
                        res = self.stream(handler, data + b"\xee" * extra)
                    self.assertEqual(res.val.stream, plain)
                    with self.assertLogs(self.LOGGER, level="WARNING"):
                        self.assertEqual(self.decrypt(handler, String(data + b"\xee" * extra)), plain)
            # a single partial block after the IV leaves nothing to decrypt
            with self.assertLogs(self.LOGGER, level="WARNING"):
                self.assertEqual(self.stream(handler, b"\x33" * 16 + b"\xee" * 5).val.stream, b"")

    def test_exact_blocks_do_not_warn(self):
        for handler, key in self.handlers():
            data = pkcs7_encrypt(key, b"\x33" * 16, b"x" * 32)
            result = self.assertNoLogs(lambda: self.stream(handler, data))
            self.assertEqual(result.val.stream, b"x" * 32)

    def test_wrong_password_is_still_rejected(self):
        # leniency applies to the data, never to authentication
        encrypt, _ = _v4_dictionary(method="AESV2", stmf="StdCF", strf="StdCF")
        for password in (b"wrong", b"qwerty"):
            with self.assertRaises(InvalidPasswordError):
                security_handler_factory([String(FILE_ID)], encrypt, password)
        with self.assertRaises(InvalidPasswordError):
            security_handler_factory([String(b"")], _aesv3_dictionary(), b"wrong")

    def test_document_with_a_zero_length_encrypted_stream(self):
        encrypt, key = _v4_dictionary(method="AESV2")
        data = _build_encrypted_pdf(encrypt, key, lambda num, gen, plain: b"")
        doc = PDFDocument(io.BytesIO(data))
        self.assertEqual(doc.parser.locate_object(6, 0).stream, b"")
        self.assertEqual(doc.parser.locate_object(4, 0).stream, CONTENT)


# Known-answer values for the revision 5 user password algorithm with the salts of
# ``_aesv3_dictionary``: SHA-256 of ``password + b"v" * 8`` (validation) and of
# ``password + b"k" * 8`` (key). They are fixed test vectors computed offline.
_CAFE_NFC = (  # "caf\u00e9"
    "c11d3d1cd2feec0b33d68882ce4d5221c303d3f05cc341804181970d2e7c3613",
    "a3f0ecdf61a5494f7e899fffd3d106568ce4c253dd3ed3e476c4645f130120fc",
)
_CAFE_NFD = (  # "cafe\u0301"
    "fe97200b24409fb9d60267972702ddedef679b44f7b911d166d30002148a7115",
    "e235807bc72e055b4c34af4e9df41d81ea665a0ba677337e7a16d80d2397ebf5",
)
NFC = u"caf\u00e9"
NFD = u"cafe\u0301"


def _aesv3_dictionary_for(known_answers):
    validation, key_hash = (bytes(bytearray.fromhex(h)) for h in known_answers)
    file_key = bytes(bytearray(range(32)))
    return {
        "V": 5, "R": 5, "P": -4,
        "O": b"\x01" * 48, "OE": b"\x02" * 32,
        "U": validation + b"v" * 8 + b"k" * 8,
        "UE": AES.new(key_hash, AES.MODE_CBC, bytes(16)).encrypt(file_key),
        "StmF": "StdCF", "StrF": "StdCF", "CF": {"StdCF": {"CFM": "AESV3"}},
    }


class PasswordEncodingTests(unittest.TestCase):
    FILE_KEY = bytes(bytearray(range(32)))

    def opens(self, encrypt, password):
        try:
            return security_handler_factory([String(bytes(16))], encrypt, password)
        except InvalidPasswordError:
            return None

    def test_legacy_revisions_encode_str_as_latin1(self):
        for revision, length in ((2, 40), (3, 128)):
            encrypt = _rc4_dictionary(revision, length, b"caf\xe9")
            with self.subTest(revision=revision):
                handler = self.opens(encrypt, u"caf\u00e9")
                self.assertIsNotNone(handler)
                self.assertEqual(handler.password, b"caf\xe9")
                self.assertIsNotNone(self.opens(encrypt, b"caf\xe9"))
                # bytes are used exactly as given
                self.assertIsNone(self.opens(encrypt, b"caf\xc3\xa9"))
                self.assertIsNone(self.opens(encrypt, u"cafe"))

    def test_legacy_revisions_fall_back_to_utf8(self):
        encrypt = _rc4_dictionary(3, 128, u"caf\u00e9".encode("utf-8"))
        handler = self.opens(encrypt, u"caf\u00e9")
        self.assertIsNotNone(handler)
        self.assertEqual(handler.password, b"caf\xc3\xa9")
        self.assertIsNone(self.opens(encrypt, b"caf\xe9"))

    def test_legacy_revisions_open_with_a_str_outside_latin1(self):
        encrypt = _rc4_dictionary(3, 128, u"\u0434\u0430".encode("utf-8"))
        self.assertIsNotNone(self.opens(encrypt, u"\u0434\u0430"))

    def test_owner_password_uses_the_same_encodings(self):
        owner_encrypt = _rc4_dictionary(3, 128, b"qwerty")
        self.assertIsNotNone(self.opens(owner_encrypt, u"qwerty"))
        self.assertIsNone(self.opens(owner_encrypt, u"qwertz"))

    def test_revision_5_normalizes_composed_and_decomposed_spellings(self):
        encrypt = _aesv3_dictionary_for(_CAFE_NFC)
        for password in (NFC, NFD, NFC.encode("utf-8")):
            with self.subTest(password=password):
                handler = self.opens(encrypt, password)
                self.assertIsNotNone(handler)
                self.assertEqual(handler.key, self.FILE_KEY)
        # bytes are used exactly as given
        self.assertIsNone(self.opens(encrypt, NFD.encode("utf-8")))
        self.assertIsNone(self.opens(encrypt, u"cafe"))

    def test_revision_5_falls_back_to_the_raw_form(self):
        # a writer that did not normalize the password it was given
        encrypt = _aesv3_dictionary_for(_CAFE_NFD)
        self.assertIsNotNone(self.opens(encrypt, NFD))
        self.assertIsNone(self.opens(encrypt, NFC))
        self.assertIsNone(self.opens(encrypt, NFC.encode("utf-8")))

    def test_document_opens_with_str_password(self):
        from .test_encryption_updates import encrypted_file_with
        data = encrypted_file_with(_rc4_dictionary(3, 128, b"caf\xe9"))
        self.assertEqual(PDFDocument(io.BytesIO(data), password=u"caf\u00e9").header.version, "1.6")
        with self.assertRaises(InvalidPasswordError):
            PDFDocument(io.BytesIO(data), password=u"cafe")

    def test_candidates(self):
        self.assertEqual(password_candidates(None, 3), [b""])
        self.assertEqual(password_candidates(b"x\xff", 5), [b"x\xff"])
        self.assertEqual(password_candidates(u"abc", 3), [b"abc"])
        self.assertEqual(password_candidates(u"abc", 5), [b"abc"])
        self.assertEqual(password_candidates(NFC, 4), [b"caf\xe9", b"caf\xc3\xa9"])
        self.assertEqual(password_candidates(NFD, 5), [b"caf\xc3\xa9", b"cafe\xcc\x81"])
        self.assertEqual(password_candidates(u"\u0434", 3), [u"\u0434".encode("utf-8")])
        with self.assertRaises(TypeError):
            password_candidates(1, 3)
        with self.assertRaises(ValueError):
            password_candidates(u"bad\ud800", 3)

    def test_saslprep(self):
        self.assertEqual(saslprep(NFD), NFC)
        self.assertEqual(saslprep(u"a\u00a0b\u3000c"), u"a b c")
        self.assertEqual(saslprep(u"so\u00adft\u200b"), u"soft")
        self.assertEqual(saslprep(u"\uff21\u2168"), u"AIX")
        self.assertEqual(saslprep(u"plain"), u"plain")


if __name__ == "__main__":
    unittest.main()
