import unittest
import zlib
from base64 import a85encode
from binascii import hexlify
from io import BytesIO
from unittest import mock

from PIL import Image

from pdfreader import PDFDocument, SimplePDFViewer
from pdfreader.exceptions import ImageConversionError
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


if __name__ == "__main__":
    unittest.main()
