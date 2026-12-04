import os
import unittest

from . import PDFDocument, SimplePDFViewer
from .exceptions import InvalidPasswordError
from .securityhandler import StandardSecurityHandlerV4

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


if __name__ == "__main__":
    unittest.main()
