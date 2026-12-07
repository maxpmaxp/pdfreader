import tracemalloc
import unittest

from .exceptions import ImageConversionError
from .test_pillow import RGB_JPEG, inline_images, xobject_image


def pixels(pil):
    """ Pixels of the image as a list of tuples (or ints for one band) """
    access = pil.load()
    return [access[x, y] for y in range(pil.size[1]) for x in range(pil.size[0])]


class SampleDepthTest(unittest.TestCase):
    """ RGB and CMYK images with 16, 4, 2 and 1 bits per component """

    def image(self, colorspace, bits, width, height, data):
        return xobject_image(
            b"/Width %d /Height %d /ColorSpace /%s /BitsPerComponent %d" % (width, height, colorspace, bits),
            data).to_Pillow()

    def test_rgb_8_bit_is_unchanged(self):
        pil = self.image(b"DeviceRGB", 8, 2, 1, bytes([1, 2, 3, 4, 5, 6]))
        self.assertEqual(pil.mode, "RGB")
        self.assertEqual(pixels(pil), [(1, 2, 3), (4, 5, 6)])

    def test_rgb_16_bit_uses_the_most_significant_byte(self):
        data = bytes.fromhex("10aa 20bb 30cc  40dd 50ee 60ff  0102 0304 0506  ffff 0000 8001")
        pil = self.image(b"DeviceRGB", 16, 2, 2, data)
        self.assertEqual(pil.mode, "RGB")
        self.assertEqual(pixels(pil), [(0x10, 0x20, 0x30), (0x40, 0x50, 0x60), (1, 3, 5), (255, 0, 0x80)])

    def test_cmyk_16_bit(self):
        pil = self.image(b"DeviceCMYK", 16, 1, 1, bytes.fromhex("11ff 2200 3380 4401"))
        self.assertEqual(pil.mode, "CMYK")
        self.assertEqual(pixels(pil), [(0x11, 0x22, 0x33, 0x44)])

    def test_rgb_1_bit_rows_are_padded_to_bytes(self):
        # 3 pixels of 3 bits make 9 bits, so every row occupies two bytes
        data = bytes([0b10101011, 0b10000000, 0b00011100, 0b00000000])
        pil = self.image(b"DeviceRGB", 1, 3, 2, data)
        self.assertEqual(pixels(pil), [(255, 0, 255), (0, 255, 0), (255, 255, 255),
                                       (0, 0, 0), (255, 255, 255), (0, 0, 0)])

    def test_rgb_2_bit(self):
        # one pixel is 6 bits, one byte per row
        pil = self.image(b"DeviceRGB", 2, 1, 2, bytes([0b00011100, 0b10101000]))
        self.assertEqual(pixels(pil), [(0, 85, 255), (170, 170, 170)])

    def test_rgb_4_bit(self):
        pil = self.image(b"DeviceRGB", 4, 1, 1, bytes([0xF0, 0x80]))
        self.assertEqual(pixels(pil), [(255, 0, 136)])

    def test_cmyk_4_bit_and_2_bit_and_1_bit(self):
        pil = self.image(b"DeviceCMYK", 4, 1, 1, bytes([0x0F, 0x84]))
        self.assertEqual(pixels(pil), [(0, 255, 136, 68)])
        pil = self.image(b"DeviceCMYK", 2, 1, 1, bytes([0b00011011]))
        self.assertEqual(pixels(pil), [(0, 85, 170, 255)])
        pil = self.image(b"DeviceCMYK", 1, 1, 1, bytes([0b10100000]))
        self.assertEqual(pixels(pil), [(255, 0, 255, 0)])

    def test_short_data_is_padded(self):
        pil = self.image(b"DeviceRGB", 16, 2, 1, bytes.fromhex("10aa 20"))
        self.assertEqual(pixels(pil), [(0x10, 0x20, 0), (0, 0, 0)])

    def test_unsupported_bits_per_component_is_an_error(self):
        for colorspace in (b"DeviceRGB", b"DeviceCMYK", b"DeviceGray"):
            with self.subTest(colorspace=colorspace), self.assertRaises(ImageConversionError):
                self.image(colorspace, 3, 1, 1, bytes(4))

    def test_huge_declared_size_is_rejected_before_allocating(self):
        for bits in (16, 4, 1):
            image = xobject_image(
                b"/Width 8000 /Height 8000 /ColorSpace /DeviceRGB /BitsPerComponent %d" % bits, b"\0\0\0")
            tracemalloc.start()
            try:
                with self.assertRaises(ImageConversionError):
                    image.to_Pillow()
                peak = tracemalloc.get_traced_memory()[1]
            finally:
                tracemalloc.stop()
            self.assertLess(peak, 8 * 1024 * 1024)


class ImageConversionErrorTest(unittest.TestCase):
    """ Broken image dictionaries and data give ImageConversionError, not ValueError or TypeError """

    def image(self, entries, data):
        return xobject_image(entries, data)

    def test_short_image_mask_data_is_padded(self):
        pil = self.image(b"/Width 8 /Height 4 /ImageMask true /BitsPerComponent 1", b"\xff\x0f").to_Pillow()
        self.assertEqual(pil.size, (8, 4))
        self.assertEqual(pil.tobytes(), b"\xff\x0f\x00\x00")

    def test_short_ccitt_data_is_padded(self):
        # Group 4 data of one blank row is shorter than 3 declared rows
        pil = self.image(b"/Width 8 /Height 3 /ColorSpace /DeviceGray /BitsPerComponent 1"
                         b" /Filter /CCITTFaxDecode /DecodeParms << /K -1 /Columns 8 >>", b"\x10\x01").to_Pillow()
        self.assertEqual(pil.size, (8, 3))

    def test_short_jbig2_mask_data_is_an_error(self):
        image = self.image(b"/Width 8 /Height 8 /ImageMask true /Filter /JBIG2Decode", b"\x01\x02")
        with self.assertRaises(ImageConversionError):
            image.to_Pillow()

    def test_short_indexed_8_bit_data_is_padded(self):
        pil = self.image(b"/Width 2 /Height 2 /BitsPerComponent 8"
                         b" /ColorSpace [/Indexed /DeviceRGB 1 <FF000000FF00>]", b"\x01\x01").to_Pillow()
        self.assertEqual(list(pil.tobytes()), [1, 1, 0, 0])
        self.assertEqual(pixels(pil.convert("RGB")), [(0, 255, 0), (0, 255, 0), (255, 0, 0), (255, 0, 0)])

    def test_indexed_with_an_array_base(self):
        pil = self.image(b"/Width 2 /Height 1 /BitsPerComponent 8"
                         b" /ColorSpace [/Indexed [/CalRGB << /WhitePoint [0.9642 1 0.8249] /Gamma [2.2 2.2 2.2] /Matrix [0.4361 0.2225 0.0139 0.3851 0.7169 0.0971 0.1431 0.0606 0.7141] >>] 1 <FF000000FF00>]",
                         b"\x00\x01").to_Pillow()
        # sRGB-like primaries: pure red and green stay (within the rounding of the matrix)
        for actual, expected in zip(pixels(pil.convert("RGB")), [(255, 0, 0), (0, 255, 0)]):
            self.assertTrue(all(abs(a - e) <= 3 for a, e in zip(actual, expected)), actual)

    def test_indexed_without_a_lookup_table(self):
        for colorspace in (b"[/Indexed /DeviceRGB 1]", b"[/Indexed /DeviceRGB 1 5]", b"[/Indexed /Pattern 1 <00>]"):
            with self.subTest(colorspace=colorspace), self.assertRaises(ImageConversionError):
                self.image(b"/Width 1 /Height 1 /BitsPerComponent 8 /ColorSpace " + colorspace, b"\x00").to_Pillow()

    def test_real_width_and_height_that_are_integers(self):
        pil = self.image(b"/Width 2.0 /Height 1.0 /ColorSpace /DeviceGray /BitsPerComponent 8",
                         b"\x05\x06").to_Pillow()
        self.assertEqual(pil.size, (2, 1))
        self.assertEqual(list(pil.tobytes()), [5, 6])

    def test_missing_or_fractional_size_is_an_error(self):
        for entries in (b"/Height 1 /ColorSpace /DeviceGray", b"/Width 1 /ColorSpace /DeviceGray",
                        b"/Width 1.5 /Height 1 /ColorSpace /DeviceGray",
                        b"/Height 1 /ImageMask true", b"/Width 1 /ImageMask true",
                        b"/Width 1 /Height /Two /ColorSpace /DeviceGray"):
            with self.subTest(entries=entries), self.assertRaises(ImageConversionError):
                self.image(entries, b"\x00").to_Pillow()

    def test_real_size_does_not_bypass_the_size_guard(self):
        image = self.image(b"/Width 100000.0 /Height 100000.0 /ColorSpace /DeviceGray /BitsPerComponent 8",
                           b"\x00\x01")
        tracemalloc.start()
        try:
            with self.assertRaises(ImageConversionError):
                image.to_Pillow()
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertLess(peak, 8 * 1024 * 1024)

    def test_real_decode_of_a_mask(self):
        pil = self.image(b"/Width 8 /Height 1 /ImageMask true /Decode [1.0 0.0]", b"\x0f").to_Pillow()
        self.assertEqual(pil.tobytes(), b"\xf0")

    def test_real_decode_of_a_gray_image(self):
        pil = self.image(b"/Width 2 /Height 1 /ColorSpace /DeviceGray /BitsPerComponent 8"
                         b" /Decode [1.0 0.0]", b"\x0a\xfa").to_Pillow()
        self.assertEqual(list(pil.tobytes()), [245, 5])

    def test_inline_mask_with_real_decode_and_short_data(self):
        images = inline_images(b"/W 8 /H 2 /IM true /D [1.0 0.0]", b"\x0f")
        self.assertEqual(images[0].to_Pillow().tobytes(), b"\xf0\xff")


class InlineImageFlagsTest(unittest.TestCase):
    def test_false_flags_are_the_same_for_full_names_and_abbreviations(self):
        full = inline_images(b"/Width 1 /Height 1 /ColorSpace /DeviceGray /BitsPerComponent 8"
                             b" /ImageMask false /Interpolate false", b"\x00")[0]
        short = inline_images(b"/W 1 /H 1 /CS /G /BPC 8 /IM false /I false", b"\x00")[0]
        for image in (full, short):
            self.assertIs(image.ImageMask, False)
            self.assertIs(image.Interpolate, False)

    def test_true_flags_and_missing_flags(self):
        image = inline_images(b"/W 8 /H 1 /IM true /I true", b"\x00")[0]
        self.assertIs(image.ImageMask, True)
        self.assertIs(image.Interpolate, True)
        image = inline_images(b"/W 1 /H 1 /CS /G /BPC 8", b"\x00")[0]
        self.assertIsNone(image.ImageMask)
        self.assertIsNone(image.Interpolate)


class InvalidImageSizeTest(unittest.TestCase):
    """ Declared sizes that no bitmap can have raise ImageConversionError, nothing else """

    SIZES = (
        (b"99999999999", b"0"), (b"0", b"1"), (b"1", b"0"), (b"0", b"0"), (b"-1", b"1"), (b"1", b"-5"),
        (b"99999999999", b"99999999999"), (b"2147483648", b"1"), (b"1", b"4294967296"),
        (b"99999999999999999999", b"1"),
    )
    COLOUR = (
        b"", b" /ColorSpace /DeviceGray /BitsPerComponent 8", b" /ColorSpace /DeviceRGB /BitsPerComponent 4",
        b" /ColorSpace /DeviceCMYK /BitsPerComponent 16", b" /ColorSpace [/Indexed /DeviceRGB 1 <000000ffffff>]"
        b" /BitsPerComponent 1", b" /BitsPerComponent 1", b" /ImageMask true", b" /ImageMask true /BitsPerComponent 1",
        b" /Filter /CCITTFaxDecode /ColorSpace /DeviceGray /BitsPerComponent 1",
        b" /ImageMask true /Filter /JBIG2Decode",
    )

    def test_inline_image_sizes_from_the_audit(self):
        for entries in (b"/W 99999999999 /H 0", b"/W 0 /H 1 /BPC 1", b"/W 0 /H 1 /IM true"):
            with self.subTest(entries):
                image = inline_images(entries, b"\x00")[0]
                with self.assertRaises(ImageConversionError):
                    image.to_Pillow()

    def test_xobject_sizes_of_every_kind_of_image(self):
        for width, height in self.SIZES:
            for colour in self.COLOUR:
                entries = b"/Width " + width + b" /Height " + height + colour
                with self.subTest(entries):
                    with self.assertRaises(ImageConversionError):
                        xobject_image(entries, b"\x00" * 8).to_Pillow()

    def test_inline_image_sizes_of_every_kind_of_image(self):
        for width, height in self.SIZES:
            for colour in self.COLOUR:
                entries = (b"/W " + width + b" /H " + height + colour.replace(b"/ColorSpace", b"/CS")
                           .replace(b"/BitsPerComponent", b"/BPC").replace(b"/ImageMask", b"/IM")
                           .replace(b"/DeviceGray", b"/G").replace(b"/DeviceRGB", b"/RGB")
                           .replace(b"/DeviceCMYK", b"/CMYK").replace(b"/Filter /CCITTFaxDecode", b"/F /CCF")
                           .replace(b"/Filter /JBIG2Decode", b"/F /JBIG2Decode"))
                with self.subTest(entries):
                    image = inline_images(entries, b"\x00" * 8)[0]
                    with self.assertRaises(ImageConversionError):
                        image.to_Pillow()

    def test_jpeg_with_an_invalid_declared_size_is_still_read_from_the_data(self):
        # the size of a DCT image comes from the JPEG data
        for width, height in self.SIZES:
            entries = b"/Width " + width + b" /Height " + height + b" /Filter /DCTDecode"
            with self.subTest(entries):
                self.assertEqual(xobject_image(entries, RGB_JPEG).to_Pillow().size, (2, 2))

    def test_sizes_that_fit_are_unchanged(self):
        pil = xobject_image(b"/Width 2.0 /Height 1 /ColorSpace /DeviceGray /BitsPerComponent 1", b"\x80").to_Pillow()
        self.assertEqual(pil.size, (2, 1))


if __name__ == "__main__":
    unittest.main()
