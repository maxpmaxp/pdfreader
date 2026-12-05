import hashlib
import os
import io
import struct
import unittest
import zlib

from Crypto.Cipher import AES

from . import PDFDocument, SimplePDFViewer
from .exceptions import InvalidPasswordError
from .securityhandler import (
    StandardSecurityHandler,
    StandardSecurityHandlerV4,
    StandardSecurityHandlerV5,
    security_handler_factory,
)
from .types.native import Dictionary, HexString, IndirectObject, Stream, String

SAMPLE = os.path.join(
    os.path.dirname(os.path.dirname(__file__)),
    "doc", "examples", "pdfs", "encrypted-board-memo.pdf",
)
USER_PASSWORD = "qwerty"
OWNER_PASSWORD = "harbourlight-owner-only"


class EncryptedBoardMemoTests(unittest.TestCase):
    """The AES-128 (V4/R4) sample is a user-password protected document."""

    def open(self, **kwargs):
        stream = open(SAMPLE, "rb")
        self.addCleanup(stream.close)
        return PDFDocument(stream, **kwargs)

    def test_uses_aes128_standard_handler(self):
        handler = self.open(password=USER_PASSWORD).parser.security_handler
        self.assertIsInstance(handler, StandardSecurityHandlerV4)
        self.assertEqual((handler.v, handler.r, handler.length), (4, 4, 128))
        self.assertEqual(handler.cfm["StdCF"].__name__, "decrypt_aes128")
        self.assertEqual((handler.stmf, handler.strf), ("StdCF", "StdCF"))

    def test_missing_empty_and_wrong_passwords_are_rejected(self):
        with self.assertRaises(InvalidPasswordError):
            self.open()
        for password in ("", "wrong password", USER_PASSWORD.upper()):
            with self.assertRaises(InvalidPasswordError):
                self.open(password=password)

    def test_user_and_owner_passwords_open_the_document(self):
        for password in (USER_PASSWORD, OWNER_PASSWORD):
            self.assertEqual(self.open(password=password).header.version, "1.6")

    def test_page_text_is_decrypted(self):
        stream = open(SAMPLE, "rb")
        self.addCleanup(stream.close)
        viewer = SimplePDFViewer(stream, password=USER_PASSWORD)
        viewer.render()
        text = "".join(viewer.canvas.strings)
        self.assertTrue(text.startswith("Harbourlight Community Garden"))
        self.assertTrue(text.endswith("by Friday."))
        # Kerning in the TJ arrays splits the text into many fragments.
        self.assertGreater(len(viewer.canvas.strings), 100)

    def test_stream_length_is_an_indirect_reference(self):
        with open(SAMPLE, "rb") as stream:
            raw = stream.read()
        self.assertRegex(raw, rb"/Filter /FlateDecode /Length \d+ 0 R")


def pkcs7_encrypt(key, iv, plain):
    """Independent AES-CBC encryption with PKCS#7 padding (ISO 32000-1, 7.6.2)."""
    pad = 16 - len(plain) % 16
    cipher = AES.new(key, AES.MODE_CBC, iv)
    return iv + cipher.encrypt(plain + bytes(bytearray([pad] * pad)))


class AesPaddingTests(unittest.TestCase):
    LENGTHS = (0, 1, 15, 16, 17, 31, 32)

    @staticmethod
    def plain(n):
        return bytes(bytearray((7 * i + 3) % 251 for i in range(n)))

    def v4_handler(self):
        with open(SAMPLE, "rb") as stream:
            return PDFDocument(stream, password=USER_PASSWORD).parser.security_handler

    def v4_key(self, handler, num, gen):
        key = handler.key + struct.pack("<L", num)[:3] + struct.pack("<L", gen)[:2] + b"sAlT"
        return hashlib.md5(key).digest()

    def test_v4_decrypt_aes128_removes_padding(self):
        handler = self.v4_handler()
        key = self.v4_key(handler, 12, 0)
        for n in self.LENGTHS:
            plain = self.plain(n)
            data = pkcs7_encrypt(key, b"\x11" * 16, plain)
            self.assertEqual(handler.decrypt_aes128(12, 0, data), plain, n)

    def test_v4_strings_are_decrypted_without_padding(self):
        handler = self.v4_handler()
        key = self.v4_key(handler, 12, 0)
        for n in self.LENGTHS:
            plain = self.plain(n)
            data = pkcs7_encrypt(key, b"\x22" * 16, plain)
            res = handler.decrypt(IndirectObject(12, 0, String(data)))
            self.assertEqual(res, plain, n)
            res = handler.decrypt(IndirectObject(12, 0, HexString(data.hex())))
            self.assertEqual(res, plain, n)

    def test_v4_streams_are_decrypted_without_padding(self):
        handler = self.v4_handler()
        key = self.v4_key(handler, 5, 1)
        for n in self.LENGTHS:
            plain = self.plain(n)
            data = pkcs7_encrypt(key, b"\x33" * 16, plain)
            stream = Stream(Dictionary(Length=len(data)), data)
            res = handler.decrypt(IndirectObject(5, 1, stream))
            self.assertEqual(res.val.stream, plain, n)
            self.assertEqual(res.val.dictionary["Length"], n)

    def test_v4_invalid_padding_is_left_unchanged(self):
        handler = self.v4_handler()
        key = self.v4_key(handler, 3, 0)
        iv = b"\x44" * 16
        # Last plaintext byte is not a valid pad length / pad bytes disagree / zero pad byte.
        for last in (b"\x00", b"\x11", b"\xff"):
            plain = self.plain(15) + last
            data = iv + AES.new(key, AES.MODE_CBC, iv).encrypt(plain)
            self.assertEqual(handler.decrypt_aes128(3, 0, data), plain)
        plain = self.plain(14) + b"\x01\x02"
        data = iv + AES.new(key, AES.MODE_CBC, iv).encrypt(plain)
        self.assertEqual(handler.decrypt_aes128(3, 0, data), plain)

    def test_v4_iv_only_data_is_empty(self):
        handler = self.v4_handler()
        self.assertEqual(handler.decrypt_aes128(3, 0, b"\x00" * 16), b"")

    def test_v5_decrypt_aes256_removes_padding(self):
        handler = object.__new__(StandardSecurityHandlerV5)
        handler.key = bytes(bytearray(range(32)))
        for n in self.LENGTHS:
            plain = self.plain(n)
            data = pkcs7_encrypt(handler.key, b"\x55" * 16, plain)
            self.assertEqual(handler.decrypt_aes256(9, 0, data), plain, n)
        plain = self.plain(15) + b"\x00"
        iv = b"\x66" * 16
        data = iv + AES.new(handler.key, AES.MODE_CBC, iv).encrypt(plain)
        self.assertEqual(handler.decrypt_aes256(9, 0, data), plain)


class EncryptedStringsTests(unittest.TestCase):
    """Strings nested in dictionaries/arrays are encrypted per indirect object."""

    def test_info_strings_of_the_sample_are_decrypted(self):
        with open(SAMPLE, "rb") as stream:
            doc = PDFDocument(stream, password=USER_PASSWORD)
            self.assertEqual(doc.metadata, {
                "Title": "Spring seed order",
                "Author": "Harbourlight treasurer",
                "Subject": "Confidential board memo",
                "Creator": "example generator",
            })

    def build_pdf(self, extra_info=""):
        """Encrypted PDF with xref and object streams, built with the sample's key material."""
        with open(SAMPLE, "rb") as stream:
            handler = PDFDocument(stream, password=USER_PASSWORD).parser.security_handler
            file_id = PDFDocument(stream, password=USER_PASSWORD).trailer.id[0]
        self.handler = handler

        def enc(num, plain):
            key = hashlib.md5(
                handler.key + struct.pack("<L", num)[:3] + b"\x00\x00" + b"sAlT").digest()
            return pkcs7_encrypt(key, bytes(bytearray([num] * 16)), plain)

        def hexs(num, plain):
            return "<" + enc(num, plain).hex() + ">"

        objstm_body = b"6 0 << /Plain <48656c6c6f> /Lit (Hi) >>"
        objstm_payload = b"6 0 " + objstm_body[4:]
        first = len(b"6 0 ")
        objstm = enc(5, zlib.compress(objstm_payload))
        bodies = {
            1: "<< /Type /Catalog /Pages 2 0 R /Meta 6 0 R >>",
            2: "<< /Type /Pages /Kids [] /Count 0 >>",
            3: "<< /Title %s /Nested << /List [ %s << /Deep %s >> ] >> %s >>" % (
                hexs(3, b"Top"), hexs(3, b"In array"), hexs(3, b"Deep value"),
                extra_info.replace("@", hexs(3, b"Reason text"))),
            4: "<< /Filter /Standard /V 4 /R 4 /Length 128 "
               "/CF << /StdCF << /AuthEvent /DocOpen /CFM /AESV2 /Length 16 >> >> "
               "/StmF /StdCF /StrF /StdCF /O <%s> /U <%s> /P %d >>" % (
                   handler.o.hex(), handler.u.hex(), handler.p),
        }
        out = bytearray(b"%PDF-1.6\n")
        offsets = {}
        for num in sorted(bodies):
            offsets[num] = len(out)
            out += ("%d 0 obj\n%s\nendobj\n" % (num, bodies[num])).encode("latin-1")
        offsets[5] = len(out)
        out += (b"5 0 obj\n<< /Type /ObjStm /N 1 /First %d /Filter /FlateDecode /Length %d >>\nstream\n"
                % (first, len(objstm)) + objstm + b"\nendstream\nendobj\n")
        xref_at = len(out)
        rows = bytearray(b"\x00\x00\x00\x00\x00\xff")
        for num in range(1, 6):
            rows += b"\x01" + offsets[num].to_bytes(4, "big") + b"\x00"
        rows += b"\x02" + (5).to_bytes(4, "big") + b"\x00\x00"
        rows += b"\x01" + xref_at.to_bytes(4, "big") + b"\x00"
        out += (b"7 0 obj\n<< /Type /XRef /Size 8 /W [1 4 1] /Root 1 0 R /Info 3 0 R "
                b"/Encrypt 4 0 R /ID [<%s> <%s>] /Length %d >>\nstream\n"
                % (file_id.encode(), file_id.encode(), len(rows)) + bytes(rows) +
                b"\nendstream\nendobj\nstartxref\n%d\n%%%%EOF\n" % xref_at)
        return bytes(out)

    def open_built(self, extra_info=""):
        return PDFDocument(io.BytesIO(self.build_pdf(extra_info)), password=USER_PASSWORD)

    def test_signature_contents_is_not_decrypted(self):
        raw = "<00112233445566778899AABBCCDDEEFF00112233445566778899AABBCCDDEEFF>"
        for head in ("/Type /Sig /ByteRange [0 1 2 3]", "/Type /Sig", "/Type /DocTimeStamp",
                     "/ByteRange [0 1 2 3]"):
            sig = "/Sig << %s /Contents %s /Reason @ >>" % (head, raw)
            info = self.open_built(sig).parser.locate_object(3, 0)
            self.assertEqual(info["Sig"]["Contents"], HexString(raw[1:-1]), head)
            self.assertIsInstance(info["Sig"]["Contents"], HexString)
            self.assertEqual(info["Sig"]["Reason"], b"Reason text", head)

    def test_contents_of_other_dictionaries_is_decrypted(self):
        info = self.open_built("/Other << /Contents @ >>").parser.locate_object(3, 0)
        self.assertEqual(info["Other"]["Contents"], b"Reason text")

    def test_hex_string_shorter_than_the_iv_is_empty(self):
        # 2 bytes cannot hold the 16-byte AES IV: read as empty, with a warning
        with self.assertLogs("pdfreader.securityhandler", level="WARNING"):
            info = self.open_built("/Odd <ABC>").parser.locate_object(3, 0)
        self.assertEqual(info["Odd"], b"")

    def test_nested_strings_use_the_key_of_their_indirect_object(self):
        doc = self.open_built()
        info = doc.parser.locate_object(3, 0)
        self.assertEqual(info["Title"], b"Top")
        self.assertEqual(info["Nested"]["List"][0], b"In array")
        self.assertEqual(info["Nested"]["List"][1]["Deep"], b"Deep value")
        self.assertEqual(doc.metadata["Title"], "Top")

    def test_object_stream_members_are_not_decrypted_again(self):
        doc = self.open_built()
        member = doc.parser.locate_object(6, 0)
        self.assertEqual(member["Lit"], b"Hi")
        self.assertEqual(member["Plain"].to_bytes(), b"Hello")

    def test_encrypt_dictionary_and_trailer_id_stay_raw(self):
        doc = self.open_built()
        handler = doc.parser.security_handler
        self.assertEqual(str(doc.encrypt["O"]).upper(), handler.o.hex().upper())
        trailer_id = doc.trailer.id
        self.assertEqual(len(trailer_id[0]), 32)
        obj = IndirectObject(4, 0, Dictionary(O=HexString("00" * 32), Nested=[HexString("00" * 32)]))
        res = doc.parser.decrypt_indirect_object_if_necessary(obj)
        self.assertEqual(res.val["O"], HexString("00" * 32))
        self.assertEqual(res.val["Nested"], [HexString("00" * 32)])

    def test_parsing_twice_does_not_decrypt_twice(self):
        doc = self.open_built()
        first = doc.parser.locate_object(3, 0)["Title"]
        second = doc.parser.locate_object(3, 0)["Title"]
        self.assertEqual((first, second), (b"Top", b"Top"))

    def test_unencrypted_documents_are_unaffected(self):
        for name in sorted(os.listdir(os.path.dirname(SAMPLE))):
            if name.endswith(".pdf") and name != os.path.basename(SAMPLE):
                with open(os.path.join(os.path.dirname(SAMPLE), name), "rb") as stream:
                    doc = PDFDocument(stream)
                    self.assertIsNone(doc.parser.security_handler)
                    self.assertEqual(doc.parser.unencrypted_object_ids, frozenset())


class PasswordTypeTests(unittest.TestCase):
    """Password contract: str (UTF-8), bytes, None; other types raise TypeError."""

    def open(self, password):
        stream = open(SAMPLE, "rb")
        self.addCleanup(stream.close)
        return PDFDocument(stream, password=password)

    def test_bytes_is_an_already_encoded_password(self):
        doc = self.open(USER_PASSWORD.encode("ascii"))
        self.assertEqual(doc.header.version, "1.6")
        self.assertEqual(doc.parser.security_handler.password, b"qwerty")
        with self.assertRaises(InvalidPasswordError):
            self.open(b"wrong password")

    def test_none_means_no_password(self):
        with self.assertRaises(InvalidPasswordError):
            self.open(None)
        with open(os.path.join(os.path.dirname(SAMPLE), "library-annual-report.pdf"), "rb") as stream:
            self.assertIsNone(PDFDocument(stream, password=None).parser.security_handler)

    def test_other_types_raise_type_error_before_reading_the_file(self):
        for password in (123, 1.5, True, ["qwerty"], bytearray(b"qwerty"), object()):
            with self.subTest(password=password):
                stream = io.BytesIO(b"not a pdf at all")
                with self.assertRaises(TypeError) as raised:
                    PDFDocument(stream, password=password)
                self.assertIn("password must be str, bytes or None", str(raised.exception))
                self.assertEqual(stream.tell(), 0)

    def test_unencodable_str_asks_for_bytes(self):
        with self.assertRaises(ValueError) as raised:
            self.open("bad\ud800password")
        self.assertIn("bytes", str(raised.exception))

    def test_unrelated_errors_are_not_reported_as_invalid_dictionary(self):
        with self.assertRaises(TypeError):
            security_handler_factory(["00"], {"V": 2}, password=123)


def _rc4_dictionary(revision, length, password):
    handler = object.__new__(StandardSecurityHandler)
    handler.docid = bytes(bytearray(16))
    handler.r = revision
    handler.p = -4
    handler.o = bytes(bytearray(range(32)))
    handler.length = length
    handler.encrypt_metadata = True
    key = handler.compute_encryption_key(password)
    return {
        "V": revision, "R": revision, "P": -4, "Length": length,
        "O": handler.o, "U": handler.compute_u(key),
    }


# Known-answer values for the user password b"qwerty" with the salts below
# (SHA-256 of password + salt, the revision 5 user-password algorithm). They
# are fixed test vectors, so no hash of a password is computed by this module.
_AESV3_VALIDATION_HASH = bytes(bytearray.fromhex(
    "b54ecab6f7ed648bee4dcc6669d20444e115b5f4ab8bc8f43fa24c1534f958ea"))
_AESV3_KEY_HASH = bytes(bytearray.fromhex(
    "3426a8a66e4984cc047a2e352614c6e366e8778db72318216948cddadd8feed0"))


def _aesv3_dictionary():
    validation_salt, key_salt = b"v" * 8, b"k" * 8
    file_key = bytes(bytearray(range(32)))
    u_hash = _AESV3_VALIDATION_HASH
    ue = AES.new(_AESV3_KEY_HASH, AES.MODE_CBC, bytes(16)).encrypt(file_key)
    return {
        "V": 5, "R": 5, "P": -4,
        "O": b"\x01" * 48, "OE": b"\x02" * 32,
        "U": u_hash + validation_salt + key_salt, "UE": ue,
        "StmF": "StdCF", "StrF": "StdCF",
        "CF": {"StdCF": {"CFM": "AESV3"}},
    }


class PasswordTypesForEveryHandlerTests(unittest.TestCase):
    """str and bytes passwords authenticate identically for all handler versions."""

    def cases(self):
        yield "RC4-40", _rc4_dictionary(2, 40, b"qwerty")
        yield "RC4-128", _rc4_dictionary(3, 128, b"qwerty")
        yield "AESV3", _aesv3_dictionary()

    def test_str_and_bytes_open_and_wrong_passwords_fail(self):
        for name, encrypt in self.cases():
            with self.subTest(handler=name):
                from_str = security_handler_factory(["00" * 16], encrypt, "qwerty")
                from_bytes = security_handler_factory(["00" * 16], encrypt, b"qwerty")
                self.assertEqual(from_str.key, from_bytes.key)
                for wrong in ("nope", b"nope", None, ""):
                    with self.assertRaises(InvalidPasswordError):
                        security_handler_factory(["00" * 16], encrypt, wrong)
                for invalid in (123, 1.5):
                    with self.assertRaises(TypeError):
                        security_handler_factory(["00" * 16], encrypt, invalid)


if __name__ == "__main__":
    unittest.main()
