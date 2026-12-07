"""Inline images found by the viewer resolve named colour spaces from the resources that drew them."""
import unittest
from io import BytesIO

from pdfreader import ImageConversionError, ResourceException
from pdfreader.types.content import InlineImage

from ..intent import ExtractionIntent
from .resources import Resources
from .simple import SimplePDFViewer

from .test_text_extraction_fixes import build_pdf, form, render

SEPARATION = (
    b"[/Separation /Spot /DeviceRGB "
    b"<< /FunctionType 2 /Domain [0 1] /C0 [1 1 1] /C1 [1 0 0] /N 1 >>]"
)
# entry 0 is green, entry 255 is blue: the samples of IMAGE are 0 and 255 for both colour spaces
INDEXED = b"[/Indexed /DeviceRGB 255 <00FF00" + b"000000" * 254 + b"0000FF>]"
IMAGE = b"q 2 0 0 2 0 0 cm BI /W 2 /H 1 /CS /Cs1 /BPC 8 ID \x00\xff\nEI Q\n"


def rgb(image, **kwargs):
    pil = image.to_Pillow(**kwargs).convert("RGB")
    return [pil.getpixel((x, 0)) for x in range(pil.size[0])]


def color_spaces(**spaces):
    return b"/ColorSpace << " + b" ".join(
        b"/" + name.encode("ascii") + b" " + body for name, body in spaces.items()
    ) + b" >>"


class InlineImageResourcesTest(unittest.TestCase):

    def test_separation_from_the_page_resources(self):
        viewer = render(build_pdf(IMAGE, page_resources=color_spaces(Cs1=SEPARATION)))
        image, = viewer.canvas.inline_images
        self.assertEqual(rgb(image), [(255, 255, 255), (255, 0, 0)])

    def test_indexed_from_the_page_resources(self):
        viewer = render(build_pdf(IMAGE, page_resources=color_spaces(Cs1=INDEXED)))
        image, = viewer.canvas.inline_images
        self.assertEqual(rgb(image), [(0, 255, 0), (0, 0, 255)])

    def test_explicit_resources_win(self):
        viewer = render(build_pdf(IMAGE, page_resources=color_spaces(Cs1=INDEXED)))
        image, = viewer.canvas.inline_images
        other = {"ColorSpace": {"Cs1": ["Indexed", "DeviceRGB", 255, b"\xff\x00\x00" + b"\x00\x00\x00" * 255]}}
        self.assertEqual(rgb(image, resources=other), [(255, 0, 0), (0, 0, 0)])

    def test_cached_canvas_keeps_the_resources(self):
        viewer = render(build_pdf(IMAGE, page_resources=color_spaces(Cs1=INDEXED)))
        viewer.render()
        image, = viewer.canvas.inline_images
        self.assertEqual(rgb(image), [(0, 255, 0), (0, 0, 255)])

    def test_missing_name_is_still_an_error(self):
        viewer = render(build_pdf(IMAGE))
        image, = viewer.canvas.inline_images
        with self.assertRaises(ImageConversionError):
            image.to_Pillow()

    def test_device_colour_space_is_unchanged(self):
        content = b"BI /W 2 /H 1 /CS /G /BPC 8 ID \x10\x20\nEI\n"
        viewer = render(build_pdf(content, page_resources=color_spaces(Cs1=INDEXED)))
        image, = viewer.canvas.inline_images
        pil = image.to_Pillow()
        self.assertEqual((pil.mode, pil.getpixel((0, 0)), pil.getpixel((1, 0))), ("L", 0x10, 0x20))

    def test_deferred_malformed_colour_space_resources_are_not_attached(self):
        viewer = render(build_pdf(b""))
        viewer.resources = Resources(_invalid_resources={"ColorSpace": ResourceException("bad")})
        image = InlineImage({"W": 1, "H": 1, "CS": "G", "BPC": 8}, b"\x10")
        viewer.on_inline_image(image)
        self.assertIsNone(image.resources)
        self.assertEqual(image.to_Pillow().getpixel((0, 0)), 0x10)


class FormInlineImageResourcesTest(unittest.TestCase):

    def pdf(self, outer_spaces=b"", inner_spaces=b""):
        extra = {
            10: form(b"/In Do", b"/Resources << /XObject << /In 11 0 R >> " + outer_spaces + b" >>"),
            11: form(IMAGE, b"/Resources << " + inner_spaces + b" >>"),
        }
        return build_pdf(b"/Out Do", extra=extra,
                         page_resources=b"/XObject << /Out 10 0 R >> " + color_spaces(Cs1=SEPARATION))

    def inner_image(self, pdf):
        image, = render(pdf).canvas.forms["Out"].forms["In"].inline_images
        return image

    def test_forms_without_colour_spaces_use_the_page_ones(self):
        self.assertEqual(rgb(self.inner_image(self.pdf())), [(255, 255, 255), (255, 0, 0)])

    def test_enclosing_form_colour_space_wins_over_the_page(self):
        pdf = self.pdf(outer_spaces=color_spaces(Cs1=INDEXED))
        self.assertEqual(rgb(self.inner_image(pdf)), [(0, 255, 0), (0, 0, 255)])

    def test_own_colour_space_of_the_form_wins(self):
        pdf = self.pdf(outer_spaces=color_spaces(Cs1=SEPARATION), inner_spaces=color_spaces(Cs1=INDEXED))
        self.assertEqual(rgb(self.inner_image(pdf)), [(0, 255, 0), (0, 0, 255)])

    def test_image_directly_in_a_form_drawn_from_the_page(self):
        extra = {10: form(IMAGE, b"/Resources << " + color_spaces(Cs1=INDEXED) + b" >>")}
        pdf = build_pdf(b"/Out Do", extra=extra, page_resources=b"/XObject << /Out 10 0 R >>")
        image, = render(pdf).canvas.forms["Out"].inline_images
        self.assertEqual(rgb(image), [(0, 255, 0), (0, 0, 255)])


class ImagesOnlyIntentTest(unittest.TestCase):

    def test_named_colour_space_is_resolved_when_only_images_are_extracted(self):
        viewer = SimplePDFViewer(BytesIO(build_pdf(IMAGE, page_resources=color_spaces(Cs1=INDEXED))))
        viewer._extraction_intent = ExtractionIntent.from_categories(["images"])
        viewer.navigate(1)
        viewer.render()
        image, = viewer.canvas.inline_images
        self.assertEqual(rgb(image), [(0, 255, 0), (0, 0, 255)])
