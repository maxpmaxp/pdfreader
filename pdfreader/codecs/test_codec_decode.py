import codecs
import unittest
from unittest.mock import Mock, patch

from . import decoder
from .codec import Codec
from .differences import DifferencesCodec
from .macroman import MacRomanCodec
from .pdfdoc import PdfDocCodec
from .standard import StandardCodec
from .winansi import WinAnsiCodec


def reference_decode(codec, data):
    """The plain definition of Codec.decode: one glyph per code."""
    result = ""
    for code in data:
        if code in codec.decode_table:
            result += codec.glyph_name_to_string(codec.decode_table[code])
        else:
            result += chr(code)
    return result


class CodecDecodeTests(unittest.TestCase):

    ALL_CODES = bytes(range(256))

    def test_every_code_decodes_as_defined(self):
        for codec in (WinAnsiCodec, MacRomanCodec, PdfDocCodec, StandardCodec):
            with self.subTest(codec=codec.name):
                expected = reference_decode(codec, self.ALL_CODES)
                for _ in range(2):
                    self.assertEqual(
                        codec.decode(self.ALL_CODES),
                        (expected, 256),
                    )

    def test_empty_and_mixed_input(self):
        self.assertEqual(WinAnsiCodec.decode(b""), ("", 0))
        self.assertEqual(WinAnsiCodec.decode(b"AB"), ("AB", 2))
        self.assertEqual(WinAnsiCodec.decode(bytearray(b"A\x80")), ("A€", 2))

    def test_differences_codecs_do_not_share_results(self):
        def encoding(*differences):
            obj = Mock()
            obj.BaseEncoding = "WinAnsiEncoding"
            obj.Differences = list(differences)
            return obj

        first = DifferencesCodec(encoding(65, "W"))
        second = DifferencesCodec(encoding(65, "Y"))
        self.assertEqual(first.decode(b"A"), ("W", 1))
        self.assertEqual(second.decode(b"A"), ("Y", 1))
        self.assertEqual(first.decode(b"A"), ("W", 1))
        self.assertEqual(WinAnsiCodec.decode(b"A"), ("A", 1))

    def test_replaced_decode_table_is_used(self):
        class Table(Codec):
            decode_table = {65: "B"}

        self.assertEqual(Table.decode(b"A"), ("B", 1))
        Table.decode_table = {65: "C"}
        self.assertEqual(Table.decode(b"A"), ("C", 1))


class EncodingNameLookupTests(unittest.TestCase):

    def test_unknown_encoding_name_decodes_like_the_default_each_time(self):
        font = {"BaseFont": "Foo", "Encoding": "NoSuchEncoding"}
        subject = decoder.EncodingDecoder(font)
        subject.encoding = "NoSuchEncoding"
        for _ in range(3):
            self.assertEqual(subject.decode_string(b"Caf\xe9"), "Caf\xe9")

    def test_encoding_name_is_looked_up_once_per_decoder(self):
        subject = decoder.EncodingDecoder({"BaseFont": "Helvetica"})
        subject.encoding = "NoSuchEncoding"
        real_lookup = codecs.lookup
        names = []

        def counting_lookup(name):
            names.append(name)
            return real_lookup(name)

        with patch.object(decoder.codecs, "lookup", counting_lookup):
            for _ in range(5):
                self.assertEqual(subject.decode_string(b"abc"), "abc")

        self.assertEqual(names.count("NoSuchEncoding"), 1)

    def test_changed_encoding_name_is_honoured(self):
        subject = decoder.EncodingDecoder({"BaseFont": "Foo"})
        subject.encoding = "latin1"
        self.assertEqual(subject.decode_string(b"\x80"), "\x80")
        subject.encoding = "WinAnsiEncoding"
        self.assertEqual(subject.decode_string(b"\x80"), "€")


if __name__ == '__main__':
    unittest.main()
