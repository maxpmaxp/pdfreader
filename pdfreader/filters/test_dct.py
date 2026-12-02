import unittest
from base64 import a85encode
from io import BytesIO

from PIL import Image

from pdfreader import PDFDocument
from pdfreader.filters.dct import decode


def jpeg_bytes():
    image = Image.new("RGB", (2, 2))
    image.putdata([
        (255, 0, 0),
        (0, 255, 0),
        (0, 0, 255),
        (255, 255, 255),
    ])
    binary = BytesIO()
    image.save(binary, format="JPEG", quality=95, subsampling=0)
    return binary.getvalue()


def direct_rgb_jpeg_bytes():
    image = Image.new("RGB", (2, 2))
    image.putdata([
        (255, 0, 0),
        (0, 255, 0),
        (0, 0, 255),
        (255, 255, 255),
    ])
    binary = BytesIO()
    image.save(binary, format="JPEG", quality=95, subsampling=0,
               keep_rgb=True)
    jpeg = binary.getvalue()

    marker = jpeg.find(b"\xff\xee")
    if marker < 0:
        return None, None
    marker_length = int.from_bytes(jpeg[marker + 2:marker + 4], "big")
    markerless = jpeg[:marker] + jpeg[marker + marker_length + 2:]
    return jpeg, markerless


def markerless_cmyk_jpeg_bytes():
    image = Image.new("CMYK", (2, 2))
    image.putdata([
        (64, 128, 192, 0),
        (192, 64, 128, 32),
        (128, 192, 64, 64),
        (32, 96, 160, 128),
    ])
    binary = BytesIO()
    image.save(binary, format="JPEG", quality=95, subsampling=0)
    jpeg = binary.getvalue()

    marker = jpeg.find(b"\xff\xee")
    marker_length = int.from_bytes(jpeg[marker + 2:marker + 4], "big")
    ycck = bytearray(jpeg)
    ycck[marker + marker_length + 1] = 2
    markerless = jpeg[:marker] + jpeg[marker + marker_length + 2:]
    return jpeg, bytes(ycck), markerless


def pdf_with_jpeg(jpeg, color_transform=None, ascii85=False):
    content = b"q 2 0 0 2 0 0 cm /Im0 Do Q\n"
    decode_params = b""
    if color_transform is not None:
        params = (b"<< /ColorTransform " +
                  str(color_transform).encode("ascii") + b" >>")
        if ascii85:
            decode_params = b"/DecodeParms [null " + params + b"] "
        else:
            decode_params = b"/DecodeParms " + params + b" "
    if ascii85:
        jpeg = a85encode(jpeg) + b"~>"
        filters = b"[/ASCII85Decode /DCTDecode]"
    else:
        filters = b"/DCTDecode"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        (b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 2 2] "
         b"/Resources << /XObject << /Im0 4 0 R >> >> "
         b"/Contents 5 0 R >>"),
        (b"<< /Type /XObject /Subtype /Image /Width 2 /Height 2 "
         b"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter " +
         filters + b" "
         + decode_params + b"/Length " + str(len(jpeg)).encode("ascii") +
         b" >>\nstream\n" + jpeg + b"\nendstream"),
        (b"<< /Length " + str(len(content)).encode("ascii") +
         b" >>\nstream\n" + content + b"endstream"),
    ]

    pdf = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for number, obj in enumerate(objects, 1):
        offsets.append(len(pdf))
        pdf.extend("{} 0 obj\n".format(number).encode("ascii"))
        pdf.extend(obj)
        pdf.extend(b"\nendobj\n")

    xref_offset = len(pdf)
    pdf.extend("xref\n0 {}\n".format(len(objects) + 1).encode("ascii"))
    pdf.extend(b"0000000000 65535 f \n")
    for offset in offsets[1:]:
        pdf.extend("{:010d} 00000 n \n".format(offset).encode("ascii"))
    pdf.extend(
        ("trailer\n<< /Size {} /Root 1 0 R >>\nstartxref\n{}\n%%EOF\n"
         .format(len(objects) + 1, xref_offset).encode("ascii")))
    return bytes(pdf)


class TestDCTDecoder(unittest.TestCase):

    def test_decode_returns_jpeg_pixel_bytes(self):
        jpeg = jpeg_bytes()
        with Image.open(BytesIO(jpeg)) as image:
            image.load()
            expected = image.tobytes()

        self.assertEqual(decode(jpeg), expected)

    def test_pdf_image_filtered_decodes_dct_stream(self):
        jpeg = jpeg_bytes()
        document = PDFDocument(BytesIO(pdf_with_jpeg(jpeg)))
        page = next(document.pages())
        image = page.Resources.XObject["Im0"]

        with Image.open(BytesIO(jpeg)) as expected_image:
            expected_image.load()
            expected = expected_image.tobytes()

        self.assertEqual(image.filtered, expected)
        pillow_image = image.to_Pillow()
        self.assertEqual(pillow_image.mode, "RGB")
        self.assertEqual(pillow_image.size, (2, 2))
        self.assertEqual(pillow_image.tobytes(), expected)

    def test_pdf_image_filtered_honors_disabled_color_transform(self):
        jpeg = jpeg_bytes()
        document = PDFDocument(BytesIO(pdf_with_jpeg(jpeg, 0)))
        page = next(document.pages())

        with Image.open(BytesIO(jpeg)) as expected_image:
            expected_image.draft("YCbCr", expected_image.size)
            expected_image.load()
            expected = expected_image.tobytes()

        self.assertEqual(page.Resources.XObject["Im0"].filtered, expected)

    def test_decode_honors_enabled_color_transform(self):
        jpeg = jpeg_bytes()
        with Image.open(BytesIO(jpeg)) as expected_image:
            expected_image.load()
            expected = expected_image.tobytes()

        self.assertEqual(decode(jpeg, {"ColorTransform": 1}), expected)

    def test_decode_preserves_direct_rgb_when_transform_disabled(self):
        _, jpeg = direct_rgb_jpeg_bytes()
        if jpeg is None:
            self.skipTest("Pillow cannot generate direct RGB JPEG data")
        with Image.open(BytesIO(jpeg)) as expected_image:
            expected_image.load()
            expected = expected_image.tobytes()

        self.assertEqual(decode(jpeg, {"ColorTransform": 0}), expected)

    def test_decode_transforms_direct_rgb_components_when_enabled(self):
        _, jpeg = direct_rgb_jpeg_bytes()
        if jpeg is None:
            self.skipTest("Pillow cannot generate direct RGB JPEG data")
        with Image.open(BytesIO(jpeg)) as component_image:
            component_image.load()
            components = component_image.tobytes()
            size = component_image.size
        with Image.frombytes("YCbCr", size, components) as component_image:
            expected = component_image.convert("RGB").tobytes()

        self.assertEqual(decode(jpeg, {"ColorTransform": 1}), expected)
        self.assertEqual(decode(jpeg), expected)

    def test_decode_prefers_adobe_transform_marker(self):
        jpeg, _ = direct_rgb_jpeg_bytes()
        if jpeg is None:
            self.skipTest("Pillow cannot generate direct RGB JPEG data")
        with Image.open(BytesIO(jpeg)) as expected_image:
            expected_image.load()
            expected = expected_image.tobytes()

        self.assertEqual(decode(jpeg, {"ColorTransform": 1}), expected)

    def test_pdf_image_routes_decode_params_to_dct_filter(self):
        jpeg = jpeg_bytes()
        document = PDFDocument(BytesIO(pdf_with_jpeg(jpeg, 0, ascii85=True)))
        page = next(document.pages())

        with Image.open(BytesIO(jpeg)) as expected_image:
            expected_image.draft("YCbCr", expected_image.size)
            expected_image.load()
            expected = expected_image.tobytes()

        self.assertEqual(page.Resources.XObject["Im0"].filtered, expected)

    def test_decode_transforms_ycck_components_to_cmyk(self):
        _, marked, jpeg = markerless_cmyk_jpeg_bytes()
        with Image.open(BytesIO(marked)) as expected_image:
            expected_image.load()
            expected = expected_image.point(
                tuple(range(255, -1, -1)) * 4).tobytes()

        self.assertEqual(decode(jpeg, {"ColorTransform": 1}), expected)

    def test_decode_preserves_markerless_cmyk_sample_polarity(self):
        _, _, jpeg = markerless_cmyk_jpeg_bytes()
        with Image.open(BytesIO(jpeg)) as pillow_image:
            pillow_image.load()
            normalized = pillow_image.tobytes()
            expected = pillow_image.point(
                tuple(range(255, -1, -1)) * 4).tobytes()

        self.assertNotEqual(expected, normalized)
        self.assertEqual(decode(jpeg, {"ColorTransform": 0}), expected)


if __name__ == '__main__':
    unittest.main()
