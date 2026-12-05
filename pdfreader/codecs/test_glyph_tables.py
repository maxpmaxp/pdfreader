import codecs
import unittest

from .decoder import Decoder, _guess_encoding_by_font_name
from ..types.native import Name


def decode(encoding, code):
    return codecs.lookup(encoding).decode(bytes(bytearray([code])))[0]


class CurrencyAndBulletGlyphTests(unittest.TestCase):

    def test_currency_sign(self):
        self.assertEqual(decode("WinAnsiEncoding", 0xA4), "¤")
        self.assertEqual(decode("MacRomanEncoding", 0xDB), "¤")
        self.assertEqual(decode("PDFDocEncoding", 0xA4), "¤")
        self.assertEqual(decode("StandardEncoding", 0xA8), "¤")

    def test_bullet(self):
        self.assertEqual(decode("StandardEncoding", 0xB7), "•")
        self.assertEqual(decode("WinAnsiEncoding", 0x95), "•")

    def test_unused_winansi_codes_are_bullets(self):
        for code in (0x81, 0x8D, 0x8F, 0x90, 0x9D):
            self.assertEqual(decode("WinAnsiEncoding", code), "•", hex(code))


class StandardFontNameTests(unittest.TestCase):

    def test_oblique_standard_fonts_are_recognized(self):
        for name in ("Helvetica-Oblique", "Helvetica-BoldOblique", "Courier-Oblique"):
            self.assertEqual(_guess_encoding_by_font_name(name), "Identity-H", name)

    def test_oblique_font_decodes_like_the_upright_one(self):
        def text(base_font):
            font = dict(Type=Name("Font"), Subtype=Name("Type1"), BaseFont=Name(base_font))
            return Decoder(font).decode_string(b"Hello \xe9\x93")

        self.assertEqual(text("Helvetica-Oblique"), text("Helvetica"))
        self.assertEqual(text("Helvetica-Oblique")[:5], "Hello")


if __name__ == "__main__":
    unittest.main()
