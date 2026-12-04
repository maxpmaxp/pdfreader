import hashlib
import os
import struct
import unittest

from Crypto.Cipher import AES

from . import PDFDocument, SimplePDFViewer
from .exceptions import InvalidPasswordError
from .securityhandler import StandardSecurityHandlerV4, StandardSecurityHandlerV5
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


if __name__ == "__main__":
    unittest.main()
