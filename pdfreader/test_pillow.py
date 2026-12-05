import tracemalloc
import unittest
import zlib
from base64 import a85encode
from binascii import hexlify
from io import BytesIO
from unittest import mock

from PIL import Image

from pdfreader import PDFDocument, SimplePDFViewer
from pdfreader.exceptions import ImageConversionError
from pdfreader.filters import limits
from pdfreader.types.objects import Image as PdfImage


def build_pdf(image_dict, image_data, content=b"q 2 0 0 2 0 0 cm /Im0 Do Q\n", extra=()):
    """ One page PDF with image XObject /Im0 (or only with the content stream) """
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 20 20] "
         b"/Resources << /XObject << /Im0 4 0 R >> >> /Contents 5 0 R >>"),
        (b"<< /Type /XObject /Subtype /Image " + image_dict +
         b" /Length " + str(len(image_data)).encode("ascii") +
         b" >>\nstream\n" + image_data + b"\nendstream"),
        (b"<< /Length " + str(len(content)).encode("ascii") +
         b" >>\nstream\n" + content + b"endstream"),
    ] + list(extra)
    pdf = bytearray(b"%PDF-1.4\n")
    offsets = []
    for number, obj in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf.extend("{} 0 obj\n".format(number).encode("ascii"))
        pdf.extend(obj)
        pdf.extend(b"\nendobj\n")
    xref_offset = len(pdf)
    pdf.extend("xref\n0 {}\n".format(len(objects) + 1).encode("ascii"))
    pdf.extend(b"0000000000 65535 f \n")
    for offset in offsets:
        pdf.extend("{:010d} 00000 n \n".format(offset).encode("ascii"))
    pdf.extend(("trailer\n<< /Size {} /Root 1 0 R >>\nstartxref\n{}\n%%EOF\n"
                .format(len(objects) + 1, xref_offset).encode("ascii")))
    return bytes(pdf)


def xobject_image(image_dict, image_data, extra=()):
    document = PDFDocument(BytesIO(build_pdf(image_dict, image_data, extra=extra)))
    return next(document.pages()).Resources.XObject["Im0"]


def inline_images(image_dict, image_data):
    content = b"q 2 0 0 2 0 0 cm BI " + image_dict + b" ID " + image_data + b"\nEI Q\n"
    viewer = SimplePDFViewer(BytesIO(build_pdf(b"/Width 1 /Height 1", b"\0", content)))
    viewer.render()
    return viewer.canvas.inline_images


def jpeg(mode, pixels, size=(2, 2)):
    image = Image.new(mode, size)
    image.putdata(pixels)
    binary = BytesIO()
    image.save(binary, format="JPEG", quality=95, subsampling=0)
    return binary.getvalue()


def rgb_pixels(image):
    data = image.convert("RGB").tobytes()
    return [tuple(data[i:i + 3]) for i in range(0, len(data), 3)]


RGB_JPEG = jpeg("RGB", [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255)])


class TestGrayColorSpace(unittest.TestCase):

    def test_pil_colorspace_names(self):
        for name in ("DeviceGray", "CalGray", "G", "DeviceGrey", "CalGrey"):
            self.assertEqual(PdfImage.get_pil_colorspace(name), "L", name)
        self.assertEqual(PdfImage.get_pil_colorspace("Separation"), "P")

    def test_device_gray_8_bit(self):
        image = xobject_image(
            b"/Width 2 /Height 2 /ColorSpace /DeviceGray /BitsPerComponent 8",
            bytes([0, 85, 170, 255]))
        pil = image.to_Pillow()
        self.assertEqual(pil.mode, "L")
        self.assertEqual(list(pil.tobytes()), [0, 85, 170, 255])

    def test_device_gray_flate_decode_inverted(self):
        data = zlib.compress(bytes([0, 85, 170, 255]))
        image = xobject_image(
            b"/Width 2 /Height 2 /ColorSpace /DeviceGray /BitsPerComponent 8"
            b" /Decode [1 0] /Filter /FlateDecode", data)
        pil = image.to_Pillow()
        self.assertEqual(pil.mode, "L")
        self.assertEqual(list(pil.tobytes()), [255, 170, 85, 0])

    def test_device_gray_low_bits_rows_are_padded_to_bytes(self):
        # 3 pixels wide, 2 rows: every row occupies one byte
        pil = xobject_image(
            b"/Width 3 /Height 2 /ColorSpace /DeviceGray /BitsPerComponent 1",
            bytes([0b10100000, 0b01000000])).to_Pillow()
        self.assertEqual(list(pil.tobytes()), [255, 0, 255, 0, 255, 0])
        pil = xobject_image(
            b"/Width 3 /Height 2 /ColorSpace /DeviceGray /BitsPerComponent 2",
            bytes([0b00011011, 0b11000100])).to_Pillow()
        self.assertEqual(list(pil.tobytes()), [0, 85, 170, 255, 0, 85])
        pil = xobject_image(
            b"/Width 3 /Height 2 /ColorSpace /DeviceGray /BitsPerComponent 4",
            bytes([0x0F, 0x80, 0x31, 0x00])).to_Pillow()
        self.assertEqual(list(pil.tobytes()), [0, 255, 136, 51, 17, 0])

    def test_device_gray_16_bit_keeps_most_significant_byte(self):
        pil = xobject_image(
            b"/Width 2 /Height 1 /ColorSpace /DeviceGray /BitsPerComponent 16",
            bytes([0x12, 0x34, 0xFF, 0xFF])).to_Pillow()
        self.assertEqual(pil.mode, "L")
        self.assertEqual(list(pil.tobytes()), [0x12, 0xFF])

    def test_truncated_gray_data_is_padded(self):
        pil = xobject_image(
            b"/Width 2 /Height 2 /ColorSpace /DeviceGray /BitsPerComponent 8",
            bytes([9, 8, 7])).to_Pillow()
        self.assertEqual(list(pil.tobytes()), [9, 8, 7, 0])

    def test_inline_gray_abbreviation_with_decode(self):
        images = inline_images(b"/W 2 /H 1 /BPC 8 /CS /G /D [1 0]", bytes([10, 250]))
        self.assertEqual(len(images), 1)
        pil = images[0].to_Pillow()
        self.assertEqual(pil.mode, "L")
        self.assertEqual(list(pil.tobytes()), [245, 5])

    def test_icc_based_gray_array_colorspace(self):
        image = xobject_image(
            b"/Width 2 /Height 1 /BitsPerComponent 8 /ColorSpace [/ICCBased 6 0 R]",
            bytes([7, 9]),
            [b"<< /N 1 /Length 0 >>\nstream\n\nendstream"])
        pil = image.to_Pillow()
        self.assertEqual(pil.mode, "L")
        self.assertEqual(list(pil.tobytes()), [7, 9])


class TestIndexed(unittest.TestCase):

    def test_inline_abbreviated_indexed(self):
        images = inline_images(
            b"/W 2 /H 2 /BPC 8 /CS [/I /RGB 3 <FF000000FF000000FFFFFFFF>]", bytes([0, 1, 2, 3]))
        pil = images[0].to_Pillow()
        self.assertEqual(pil.mode, "P")
        self.assertEqual(rgb_pixels(pil),
                         [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255)])

    def test_inline_full_name_indexed_with_abbreviated_base(self):
        images = inline_images(
            b"/W 2 /H 1 /BPC 8 /CS [/Indexed /RGB 1 <102030405060>]", bytes([0, 1]))
        pil = images[0].to_Pillow()
        self.assertEqual(rgb_pixels(pil), [(16, 32, 48), (64, 80, 96)])

    def test_inline_indexed_gray_base_with_filter_abbreviation(self):
        data = hexlify(bytes([0, 1, 1, 0])) + b">"
        images = inline_images(
            b"/W 2 /H 2 /BPC 8 /F /AHx /CS [/I /G 1 <00FF>]", data)
        pil = images[0].to_Pillow()
        self.assertEqual(list(pil.convert("L").tobytes()), [0, 255, 255, 0])

    def test_indexed_4_bits_per_component(self):
        # 3 pixels wide: rows padded to bytes
        image = xobject_image(
            b"/Width 3 /Height 2 /BitsPerComponent 4"
            b" /ColorSpace [/Indexed /DeviceRGB 2 <FF000000FF000000FF>]",
            bytes([0x01, 0x20, 0x21, 0x00]))
        pil = image.to_Pillow()
        self.assertEqual(pil.mode, "P")
        self.assertEqual(rgb_pixels(pil),
                         [(255, 0, 0), (0, 255, 0), (0, 0, 255),
                          (0, 0, 255), (0, 255, 0), (255, 0, 0)])

    def test_indexed_1_bit_per_component(self):
        image = xobject_image(
            b"/Width 3 /Height 1 /BitsPerComponent 1"
            b" /ColorSpace [/Indexed /DeviceGray 1 <00FF>]", bytes([0b01100000]))
        self.assertEqual(list(image.to_Pillow().convert("L").tobytes()), [0, 255, 255])


class TestJpegFilterChains(unittest.TestCase):

    def expected(self, data):
        with Image.open(BytesIO(data)) as image:
            image.load()
            return image.mode, image.tobytes()

    def test_single_dct_filter_is_unchanged(self):
        image = xobject_image(
            b"/Width 2 /Height 2 /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode",
            RGB_JPEG)
        pil = image.to_Pillow()
        self.assertEqual((pil.mode, pil.tobytes()), self.expected(RGB_JPEG))

    def test_ascii_hex_then_dct(self):
        image = xobject_image(
            b"/Width 2 /Height 2 /ColorSpace /DeviceRGB /BitsPerComponent 8"
            b" /Filter [/ASCIIHexDecode /DCTDecode]", hexlify(RGB_JPEG) + b">")
        pil = image.to_Pillow()
        self.assertEqual((pil.mode, pil.tobytes()), self.expected(RGB_JPEG))
        self.assertEqual(pil.tobytes(), image.filtered)

    def test_flate_then_dct(self):
        image = xobject_image(
            b"/Width 2 /Height 2 /ColorSpace /DeviceRGB /BitsPerComponent 8"
            b" /Filter [/FlateDecode /DCTDecode]", zlib.compress(RGB_JPEG))
        pil = image.to_Pillow()
        self.assertEqual((pil.mode, pil.tobytes()), self.expected(RGB_JPEG))

    def test_decode_parms_array_is_aligned_with_filters(self):
        image = xobject_image(
            b"/Width 2 /Height 2 /ColorSpace /DeviceRGB /BitsPerComponent 8"
            b" /Filter [/ASCII85Decode /DCTDecode] /DecodeParms [null << /ColorTransform 1 >>]",
            a85encode(RGB_JPEG) + b"~>")
        pil = image.to_Pillow()
        self.assertEqual((pil.mode, pil.tobytes()), self.expected(RGB_JPEG))

    def test_inline_dct_chain(self):
        images = inline_images(
            b"/W 2 /H 2 /BPC 8 /CS /RGB /F [/AHx /DCT]", hexlify(RGB_JPEG) + b">")
        pil = images[0].to_Pillow()
        self.assertEqual((pil.mode, pil.tobytes()), self.expected(RGB_JPEG))


class TestCmykJpeg(unittest.TestCase):
    """ Pillow writes and reads Adobe CMYK JPEG data inverted. `filtered` gives the stored
        samples (PDF consumers undo the inversion with /Decode [1 0 1 0 1 0 1 0]) and
        `to_Pillow()` gives the ink values, as if that /Decode had been applied. """

    DICT = (b"/Width 1 /Height 1 /ColorSpace /DeviceCMYK /BitsPerComponent 8"
            b" /Filter /DCTDecode")

    def test_stored_samples_and_pillow_ink_values(self):
        data = jpeg("CMYK", [(200, 100, 50, 10)], (1, 1))
        image = xobject_image(self.DICT, data)
        pil = image.to_Pillow()
        self.assertEqual(pil.mode, "CMYK")
        self.assertEqual(pil.getpixel((0, 0)), (200, 100, 50, 10))
        stored = image.filtered
        self.assertEqual(len(stored), 4)
        for stored_value, ink in zip(stored, (200, 100, 50, 10)):
            self.assertLessEqual(abs(stored_value - (255 - ink)), 2)

    def test_cmyk_chain(self):
        data = jpeg("CMYK", [(200, 100, 50, 10)], (1, 1))
        image = xobject_image(
            b"/Width 1 /Height 1 /ColorSpace /DeviceCMYK /BitsPerComponent 8"
            b" /Filter [/ASCIIHexDecode /DCTDecode]", hexlify(data) + b">")
        self.assertEqual(image.to_Pillow().getpixel((0, 0)), (200, 100, 50, 10))


class TestImageMaskDefaults(unittest.TestCase):

    def test_xobject_mask_without_bits_per_component(self):
        image = xobject_image(b"/Width 8 /Height 1 /ImageMask true", b"\xaa")
        pil = image.to_Pillow()
        self.assertEqual(pil.mode, "1")
        self.assertEqual(list(pil.tobytes()), [0xaa])

    def test_xobject_mask_without_bits_per_component_inverted_decode(self):
        image = xobject_image(b"/Width 8 /Height 1 /ImageMask true /Decode [1 0]", b"\xaa")
        self.assertEqual(list(image.to_Pillow().tobytes()), [0x55])

    def test_inline_mask_without_bpc(self):
        images = inline_images(b"/W 8 /H 1 /IM true", b"\xaa")
        pil = images[0].to_Pillow()
        self.assertEqual(pil.mode, "1")
        self.assertEqual(list(pil.tobytes()), [0xaa])

    def test_mask_with_explicit_bits_per_component_is_unchanged(self):
        image = xobject_image(b"/Width 8 /Height 1 /ImageMask true /BitsPerComponent 1", b"\xaa")
        self.assertEqual(list(image.to_Pillow().tobytes()), [0xaa])


class TestUnsupportedMode(unittest.TestCase):

    def test_unsupported_mode_raises_conversion_error(self):
        image = xobject_image(b"/Width 1 /Height 1 /ColorSpace /DeviceGray /BitsPerComponent 8", b"\0")
        with mock.patch.object(PdfImage, "get_pil_colorspace", staticmethod(lambda cs: "LAB")):
            with self.assertRaises(ImageConversionError) as caught:
                image.to_Pillow()
        self.assertIn("LAB", str(caught.exception))
        self.assertTrue(caught.exception.recovery_action)


class TestDeclaredSizeGuard(unittest.TestCase):
    """ A declared size the decoded data cannot back is rejected before any
        allocation proportional to it. """

    PEAK_LIMIT = 8 * 1024 * 1024

    def assert_rejected(self, image_dict, data=b"\x00\x01\x02", message="3 bytes"):
        image = xobject_image(image_dict, data)
        tracemalloc.start()
        try:
            with self.assertRaises(ImageConversionError) as context:
                image.to_Pillow()
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertLess(peak, self.PEAK_LIMIT)
        self.assertIn("recovery_action", str(context.exception))
        self.assertIn(message, str(context.exception))
        self.assertIsInstance(context.exception, ValueError)

    def test_huge_gray_is_rejected_with_sizes(self):
        self.assert_rejected(
            b"/Width 100000 /Height 100000 /ColorSpace /DeviceGray /BitsPerComponent 8", message="needs")
        self.assert_rejected(
            b"/Width 8000 /Height 8000 /ColorSpace /DeviceGray /BitsPerComponent 8",
            message="needs 64000000 bytes but only 3 bytes")

    def test_huge_rgb_and_cmyk_are_rejected(self):
        self.assert_rejected(b"/Width 5000 /Height 5000 /ColorSpace /DeviceRGB /BitsPerComponent 8")
        self.assert_rejected(b"/Width 5000 /Height 5000 /ColorSpace /DeviceCMYK /BitsPerComponent 8")

    def test_huge_low_bit_depths_are_rejected(self):
        for bits in (1, 2, 4, 16):
            self.assert_rejected(
                b"/Width 8000 /Height 8000 /ColorSpace /DeviceGray /BitsPerComponent %d" % bits)

    def test_odd_bits_per_component_is_rejected(self):
        self.assert_rejected(
            b"/Width 8000 /Height 8000 /ColorSpace /DeviceGray /BitsPerComponent 3",
            message="Unsupported BitsPerComponent 3")

    def test_huge_indexed_is_rejected(self):
        for bits in (4, 8):
            self.assert_rejected(
                b"/Width 8000 /Height 8000 /BitsPerComponent %d"
                b" /ColorSpace [/Indexed /DeviceRGB 1 <FF000000FF00>]" % bits)

    def test_huge_image_mask_is_rejected(self):
        self.assert_rejected(
            b"/Width 100000 /Height 100000 /ImageMask true /BitsPerComponent 1", message="needs")
        self.assert_rejected(b"/Width 8000 /Height 8000 /ImageMask true /BitsPerComponent 1")

    def test_fully_backed_image_above_pixel_limit_is_converted(self):
        original = Image.MAX_IMAGE_PIXELS
        Image.MAX_IMAGE_PIXELS = 100
        try:
            pil = xobject_image(
                b"/Width 100 /Height 100 /ColorSpace /DeviceGray /BitsPerComponent 8",
                bytes(10000)).to_Pillow()
            self.assertEqual(pil.size, (100, 100))
            pil = xobject_image(
                b"/Width 100 /Height 100 /ImageMask true /BitsPerComponent 1 /Filter /FlateDecode",
                zlib.compress(bytes(1300))).to_Pillow()
            self.assertEqual(pil.size, (100, 100))
        finally:
            Image.MAX_IMAGE_PIXELS = original

    def test_unbacked_image_above_pixel_limit_is_rejected(self):
        original = Image.MAX_IMAGE_PIXELS
        Image.MAX_IMAGE_PIXELS = 100
        try:
            # more than 2 * MAX_PADDING bytes are missing
            self.assert_rejected(
                b"/Width 3000 /Height 3000 /ColorSpace /DeviceGray /BitsPerComponent 8",
                message="needs")
        finally:
            Image.MAX_IMAGE_PIXELS = original

    def test_jbig2_page_with_small_encoded_data_is_not_rejected(self):
        # JBIG2Decode returns the encoded bytes, their length says nothing about the bitmap
        pil = xobject_image(
            b"/Width 2480 /Height 3508 /ColorSpace /DeviceGray /BitsPerComponent 1"
            b" /Filter /JBIG2Decode", bytes(30000)).to_Pillow()
        self.assertEqual(pil.size, (2480, 3508))

    def test_jbig2_above_pixel_limit_is_rejected(self):
        original = Image.MAX_IMAGE_PIXELS
        Image.MAX_IMAGE_PIXELS = 100
        try:
            self.assert_rejected(
                b"/Width 100 /Height 100 /ColorSpace /DeviceGray /BitsPerComponent 1"
                b" /Filter /JBIG2Decode", message="not decoded")
        finally:
            Image.MAX_IMAGE_PIXELS = original

    def test_fully_backed_flate_images_above_pixel_limit_are_converted(self):
        # The decoded length decides, not the size: tiny images with a patched limit
        cases = (
            (b"/ColorSpace /DeviceGray /BitsPerComponent 8", 64 * 48, "L"),
            (b"/ColorSpace /DeviceRGB /BitsPerComponent 8", 64 * 48 * 3, "RGB"),
            (b"/ColorSpace /DeviceCMYK /BitsPerComponent 8", 64 * 48 * 4, "CMYK"),
            (b"/ColorSpace /DeviceGray /BitsPerComponent 1", 8 * 48, "L"),
            (b"/ImageMask true /BitsPerComponent 1", 8 * 48, "1"),
        )
        with mock.patch.object(Image, "MAX_IMAGE_PIXELS", 100):
            for entries, size, mode in cases:
                pil = xobject_image(
                    b"/Width 64 /Height 48 /Filter /FlateDecode " + entries,
                    zlib.compress(bytes(size))).to_Pillow()
                self.assertEqual((pil.mode, pil.size), (mode, (64, 48)), entries)

    def test_jbig2_that_cannot_be_bilevel_is_checked(self):
        for entries in (b"/ColorSpace /DeviceRGB /BitsPerComponent 8",
                        b"/ColorSpace /DeviceCMYK /BitsPerComponent 8",
                        b"/ColorSpace /DeviceGray /BitsPerComponent 8"):
            self.assert_rejected(
                b"/Width 8000 /Height 8000 /Filter /JBIG2Decode " + entries, message="needs")

    def test_jbig2_bilevel_variants_are_not_checked(self):
        # an ImageMask is exempt too, but Pillow itself needs the whole bitmap for it
        mask = xobject_image(
            b"/Width 2480 /Height 3508 /Filter /JBIG2Decode /ImageMask true /BitsPerComponent 1",
            bytes(30000))
        self.assertTrue(mask._is_passthrough())
        for entries in (b"/ColorSpace [/Indexed /DeviceRGB 1 <000000FFFFFF>] /BitsPerComponent 1",
                        b"/ColorSpace /DeviceGray /BitsPerComponent 1"):
            pil = xobject_image(
                b"/Width 2480 /Height 3508 /Filter /JBIG2Decode " + entries,
                bytes(30000)).to_Pillow()
            self.assertEqual(pil.size, (2480, 3508), entries)

    def test_rgb_low_bit_depth_keeps_padding_within_tolerance(self):
        # bits per component are ignored for RGB (8 bits assumed), as before
        pil = xobject_image(
            b"/Width 10 /Height 10 /ColorSpace /DeviceRGB /BitsPerComponent 1", bytes(5)).to_Pillow()
        self.assertEqual(pil.size, (10, 10))
        self.assert_rejected(
            b"/Width 3000 /Height 3000 /ColorSpace /DeviceRGB /BitsPerComponent 1", message="needs")

    def test_decompression_bomb_error_is_wrapped(self):
        original = Image.MAX_IMAGE_PIXELS
        Image.MAX_IMAGE_PIXELS = 1
        try:
            image = xobject_image(
                b"/Width 2 /Height 2 /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode",
                RGB_JPEG)
            with self.assertRaises(ImageConversionError):
                image.to_Pillow()
        finally:
            Image.MAX_IMAGE_PIXELS = original

    def test_truncated_data_is_still_converted(self):
        pil = xobject_image(
            b"/Width 100 /Height 100 /ColorSpace /DeviceRGB /BitsPerComponent 8",
            bytes(range(200)) * 10).to_Pillow()
        self.assertEqual(pil.size, (100, 100))
        self.assertEqual(pil.tobytes()[:2000], (bytes(range(200)) * 10))
        self.assertEqual(pil.tobytes()[2000:], bytes(30000 - 2000))
        pil = xobject_image(
            b"/Width 100 /Height 100 /ColorSpace /DeviceGray /BitsPerComponent 4", bytes(10)).to_Pillow()
        self.assertEqual(pil.size, (100, 100))

    def test_oversized_data_is_truncated(self):
        pil = xobject_image(
            b"/Width 2 /Height 1 /ColorSpace /DeviceGray /BitsPerComponent 8",
            bytes([1, 2, 3, 4])).to_Pillow()
        self.assertEqual(list(pil.tobytes()), [1, 2])


class TestPixelBufferGuard(unittest.TestCase):
    """ Few bytes of data can describe a bitmap that is many times larger once its samples are
        expanded to one byte each. The pixel buffer is bounded by limits.MAX_DECODED_SIZE. """

    def test_one_bit_gray_from_a_small_stream_is_rejected(self):
        # 30000 x 30000 samples are 112 MB of zeros packed, but 900 MB as 8 bit samples
        data = zlib.compress(bytes(30000 // 8 * 30000))
        image = xobject_image(
            b"/Width 30000 /Height 30000 /ColorSpace /DeviceGray /BitsPerComponent 1"
            b" /Filter /FlateDecode", data)
        tracemalloc.start()
        try:
            with self.assertRaises(ImageConversionError) as context:
                image.to_Pillow()
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertLess(peak, 400 * 1024 * 1024)
        self.assertIn("MAX_DECODED_SIZE", str(context.exception))
        self.assertIn("recovery_action", str(context.exception))

    def test_every_expanding_path_is_checked(self):
        cases = (
            b"/ColorSpace /DeviceGray /BitsPerComponent 1",
            b"/ColorSpace /DeviceGray /BitsPerComponent 2",
            b"/ColorSpace /DeviceGray /BitsPerComponent 4",
            b"/ColorSpace /DeviceGray /BitsPerComponent 16",
            b"/ColorSpace [/Indexed /DeviceRGB 1 <FF000000FF00>] /BitsPerComponent 1",
            b"/ColorSpace [/Indexed /DeviceRGB 1 <FF000000FF00>] /BitsPerComponent 4",
            b"/ColorSpace [/Indexed /DeviceRGB 1 <FF000000FF00>] /BitsPerComponent 8",
            b"/ColorSpace /DeviceRGB /BitsPerComponent 8",
            b"/ColorSpace /DeviceCMYK /BitsPerComponent 8",
        )
        # 5000 bytes of data (padded with zeros) describe 40000 to 160000 bytes of pixels
        data = zlib.compress(bytes(5000))
        with mock.patch.object(limits, "MAX_DECODED_SIZE", 20000):
            for entries in cases:
                with self.subTest(entries=entries):
                    image = xobject_image(
                        b"/Width 200 /Height 200 /Filter /FlateDecode " + entries, data)
                    with self.assertRaises(ImageConversionError) as context:
                        image.to_Pillow()
                    self.assertIn("MAX_DECODED_SIZE", str(context.exception))

    def test_image_within_the_limit_is_converted(self):
        with mock.patch.object(limits, "MAX_DECODED_SIZE", 40000):
            pil = xobject_image(
                b"/Width 200 /Height 200 /ColorSpace /DeviceGray /BitsPerComponent 1"
                b" /Filter /FlateDecode", zlib.compress(bytes(25 * 200))).to_Pillow()
        self.assertEqual((pil.mode, pil.size), ("L", (200, 200)))

    def test_image_mask_bits_are_checked(self):
        # 400 bytes of data are 3200 bits, held as a list item each while decoding
        data = zlib.compress(bytes(8 * 50))
        image = xobject_image(
            b"/Width 64 /Height 50 /ImageMask true /BitsPerComponent 1 /Filter /FlateDecode", data)
        with mock.patch.object(limits, "MAX_DECODED_SIZE", 3000):
            with self.assertRaises(ImageConversionError):
                image.to_Pillow()
        with mock.patch.object(limits, "MAX_DECODED_SIZE", 3200):
            self.assertEqual(image.to_Pillow().size, (64, 50))

    def test_no_limit(self):
        with mock.patch.object(limits, "MAX_DECODED_SIZE", None):
            pil = xobject_image(
                b"/Width 200 /Height 200 /ColorSpace /DeviceGray /BitsPerComponent 1"
                b" /Filter /FlateDecode", zlib.compress(bytes(25 * 200))).to_Pillow()
        self.assertEqual(pil.size, (200, 200))

    def test_jbig2_and_masks_are_not_affected(self):
        with mock.patch.object(limits, "MAX_DECODED_SIZE", 5000):
            pil = xobject_image(
                b"/Width 2480 /Height 3508 /ColorSpace /DeviceGray /BitsPerComponent 1"
                b" /Filter /JBIG2Decode", bytes(30000)).to_Pillow()
            self.assertEqual(pil.size, (2480, 3508))
            pil = xobject_image(
                b"/Width 64 /Height 48 /ImageMask true /BitsPerComponent 1 /Filter /FlateDecode",
                zlib.compress(bytes(8 * 48))).to_Pillow()
            self.assertEqual((pil.mode, pil.size), ("1", (64, 48)))


if __name__ == "__main__":
    unittest.main()
