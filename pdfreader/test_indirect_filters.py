import unittest
import zlib

from .test_pillow import xobject_image
from .types.native import Dictionary, Name, Stream

PNG_UP = b"\x00\x01\x02\x02\x01\x01"
PNG_UP_DECODED = b"\x01\x02\x02\x03"


class IndirectFilterEntriesTest(unittest.TestCase):
    """ /Filter and /DecodeParms (and what they contain) may be indirect references """

    def image(self, entries, data, *objects):
        extra = [obj for obj in objects]
        return xobject_image(b"/Width 2 /Height 2 " + entries, data, extra=extra)

    def test_indirect_filter_name(self):
        image = self.image(b"/Filter 6 0 R", zlib.compress(b"hello"), b"/FlateDecode")
        self.assertEqual(image.filtered, b"hello")

    def test_indirect_filter_array(self):
        image = self.image(b"/Filter 6 0 R", zlib.compress(b"hello"), b"[/FlateDecode]")
        self.assertEqual(image.filtered, b"hello")

    def test_indirect_filter_name_in_array(self):
        image = self.image(b"/Filter [6 0 R]", zlib.compress(b"hello"), b"/FlateDecode")
        self.assertEqual(image.filtered, b"hello")

    def test_indirect_decode_parms(self):
        image = self.image(b"/Filter /FlateDecode /DecodeParms 6 0 R", zlib.compress(PNG_UP),
                           b"<< /Predictor 12 /Columns 2 >>")
        self.assertEqual(image.filtered, PNG_UP_DECODED)

    def test_indirect_decode_parms_array(self):
        image = self.image(b"/Filter /FlateDecode /DecodeParms 6 0 R", zlib.compress(PNG_UP),
                           b"[<< /Predictor 12 /Columns 2 >>]")
        self.assertEqual(image.filtered, PNG_UP_DECODED)

    def test_indirect_dictionary_in_decode_parms_array(self):
        image = self.image(b"/Filter [/FlateDecode] /DecodeParms [6 0 R]", zlib.compress(PNG_UP),
                           b"<< /Predictor 12 /Columns 2 >>")
        self.assertEqual(image.filtered, PNG_UP_DECODED)

    def test_indirect_decode_parms_values(self):
        image = self.image(b"/Filter /FlateDecode /DecodeParms << /Predictor 6 0 R /Columns 7 0 R >>",
                           zlib.compress(PNG_UP), b"12", b"2")
        self.assertEqual(image.filtered, PNG_UP_DECODED)

    def test_stream_without_a_document(self):
        data = zlib.compress(PNG_UP)
        stream = Stream(Dictionary(Filter=Name("FlateDecode"), Length=len(data),
                                   DecodeParms={"Predictor": 12, "Columns": 2}), data)
        self.assertEqual(stream.filtered, PNG_UP_DECODED)


if __name__ == "__main__":
    unittest.main()
