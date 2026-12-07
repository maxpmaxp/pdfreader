""" /Decode, colour spaces and functions of images.

    The expected pixels are worked out by hand from ISO 32000-1: the decode mapping of 8.9.5.2
    (Dmin + v * (Dmax - Dmin) / (2^bits - 1)), DeviceCMYK to RGB of 10.3.5 (red = 1 - min(1, c + k)),
    the Lab formulas of 8.6.5.4 and the function types of 7.10.
"""
import tracemalloc
import unittest

from .colorspaces import CalGraySpace, CalRGBSpace, DeviceSpace, parse_function, resolve_colorspace
from .exceptions import ImageConversionError
from .test_pillow import inline_images, jpeg, xobject_image
from .types.native import Stream


def rgb_pixels(pil):
    pil = pil.convert("RGB")
    access = pil.load()
    return [access[x, y] for y in range(pil.size[1]) for x in range(pil.size[0])]


def pixels(pil):
    access = pil.load()
    return [access[x, y] for y in range(pil.size[1]) for x in range(pil.size[0])]


def stream_object(dictionary, data):
    return (b"<< " + dictionary + b" /Length " + str(len(data)).encode("ascii") + b" >>\nstream\n" +
            data + b"\nendstream")


LAB = b"[/Lab << /WhitePoint [0.9642 1 0.8249] /Range [-128 127 -128 127] >>]"
# a tint transform from white (tint 0) to the colour of the second array, linear (type 2)
TINT_TO_RED_RGB = b"<< /FunctionType 2 /Domain [0 1] /C0 [1 1 1] /C1 [1 0 0] /N 1 >>"


class DecodeTest(unittest.TestCase):

    def image(self, extra_dict, data, width=1, height=1, extra=()):
        return xobject_image(b"/Width %d /Height %d " % (width, height) + extra_dict, data, extra=extra)

    def test_rgb_decode_inverts_a_component(self):
        # red: 255 - 10; green and blue keep the default range
        pil = self.image(b"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Decode [1 0 0 1 0 1]",
                         bytes([10, 20, 30])).to_Pillow()
        self.assertEqual(pil.mode, "RGB")
        self.assertEqual(pixels(pil), [(245, 20, 30)])

    def test_rgb_decode_with_a_narrower_range(self):
        # red 200 -> 0 + 200 / 255 * 0.5 = 0.392 -> 100
        pil = self.image(b"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Decode [0 0.5 0 1 0 1]",
                         bytes([200, 20, 30])).to_Pillow()
        self.assertEqual(pixels(pil), [(100, 20, 30)])

    def test_cmyk_decode_inverts_every_component(self):
        pil = self.image(b"/ColorSpace /DeviceCMYK /BitsPerComponent 8 /Decode [1 0 1 0 1 0 1 0]",
                         bytes([0, 255, 100, 50])).to_Pillow()
        self.assertEqual(pil.mode, "CMYK")
        self.assertEqual(pixels(pil), [(255, 0, 155, 205)])

    def test_gray_decode_with_a_range(self):
        # 0.2 + v * 0.6 / 255: 0 -> 51, 100 -> 111, 255 -> 204
        pil = self.image(b"/ColorSpace /DeviceGray /BitsPerComponent 8 /Decode [0.2 0.8]",
                         bytes([0, 100, 255]), width=3).to_Pillow()
        self.assertEqual(pixels(pil), [51, 111, 204])

    def test_gray_four_bits_decode_inverted(self):
        pil = self.image(b"/ColorSpace /DeviceGray /BitsPerComponent 4 /Decode [1 0]",
                         bytes([0x0F]), width=2).to_Pillow()
        self.assertEqual(pixels(pil), [255, 0])

    def test_default_and_absent_decode_leave_the_pixels_alone(self):
        data = bytes([10, 20, 30, 40, 50, 60])
        absent = self.image(b"/ColorSpace /DeviceRGB /BitsPerComponent 8", data, width=2).to_Pillow()
        default = self.image(b"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Decode [0 1 0 1 0 1]",
                             data, width=2).to_Pillow()
        self.assertEqual(absent.tobytes(), data)
        self.assertEqual(default.tobytes(), data)

    def test_real_numbers_in_decode(self):
        pil = self.image(b"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Decode [1.0 0.0 0.0 1.0 0 1]",
                         bytes([10, 20, 30])).to_Pillow()
        self.assertEqual(pixels(pil), [(245, 20, 30)])

    def test_indexed_decode_reverses_the_indexes(self):
        # 2 bit indexes 0 1 2 3, Decode [3 0] maps index i to 3 - i
        lookup = b"<FF0000 00FF00 0000FF 808080>"
        data = bytes([0b00011011])
        plain = self.image(b"/ColorSpace [/Indexed /DeviceRGB 3 " + lookup + b"] /BitsPerComponent 2",
                           data, width=4).to_Pillow()
        reversed_ = self.image(
            b"/ColorSpace [/Indexed /DeviceRGB 3 " + lookup + b"] /BitsPerComponent 2 /Decode [3 0]",
            data, width=4).to_Pillow()
        red, green, blue, gray = (255, 0, 0), (0, 255, 0), (0, 0, 255), (128, 128, 128)
        self.assertEqual(rgb_pixels(plain), [red, green, blue, gray])
        self.assertEqual(rgb_pixels(reversed_), [gray, blue, green, red])
        default = self.image(
            b"/ColorSpace [/Indexed /DeviceRGB 3 " + lookup + b"] /BitsPerComponent 2 /Decode [0 3]",
            data, width=4).to_Pillow()
        self.assertEqual(rgb_pixels(default), [red, green, blue, gray])

    def test_indexed_decode_clamps_to_hival(self):
        # 8 bit indexes with Decode [0 510]: index i -> 2 i, clamped to hival 1
        pil = self.image(b"/ColorSpace [/Indexed /DeviceGray 1 <00FF>] /BitsPerComponent 8 /Decode [0 510]",
                         bytes([0, 1, 2]), width=3).to_Pillow()
        self.assertEqual(rgb_pixels(pil), [(0, 0, 0), (255, 255, 255), (255, 255, 255)])

    def test_inline_image_decode_abbreviation(self):
        images = inline_images(b"/W 1 /H 1 /CS /RGB /BPC 8 /D [1 0 0 1 0 1]", bytes([10, 20, 30]))
        self.assertEqual(pixels(images[0].to_Pillow()), [(245, 20, 30)])
        images = inline_images(b"/W 2 /H 1 /CS /G /BPC 8 /D [1 0]", bytes([0, 255]))
        self.assertEqual(pixels(images[0].to_Pillow()), [255, 0])

    def test_malformed_decode_is_an_error(self):
        for decode in (b"[0 1]", b"[0 1 0 1 0 1 0]", b"[/A 1 0 1 0 1]", b"7"):
            with self.subTest(decode=decode), self.assertRaises(ImageConversionError):
                self.image(b"/ColorSpace /DeviceRGB /BitsPerComponent 8 /Decode " + decode,
                           bytes(3)).to_Pillow()

    def test_missing_colorspace_is_an_error(self):
        with self.assertRaises(ImageConversionError):
            self.image(b"/BitsPerComponent 8", b"\0").to_Pillow()


class JpegDecodeTest(unittest.TestCase):

    def image(self, colorspace, decode, data):
        entries = b"/Width 2 /Height 2 /ColorSpace /" + colorspace + b" /BitsPerComponent 8 /Filter /DCTDecode"
        if decode:
            entries += b" /Decode " + decode
        return xobject_image(entries, data)

    def test_gray_jpeg_decode_inverts(self):
        data = jpeg("L", [0, 90, 180, 255])
        plain = self.image(b"DeviceGray", None, data).to_Pillow()
        inverted = self.image(b"DeviceGray", b"[1 0]", data).to_Pillow()
        self.assertEqual(pixels(inverted), [255 - value for value in pixels(plain)])
        self.assertEqual(pixels(self.image(b"DeviceGray", b"[0 1]", data).to_Pillow()), pixels(plain))

    def test_rgb_jpeg_decode_per_component(self):
        data = jpeg("RGB", [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255)])
        plain = pixels(self.image(b"DeviceRGB", None, data).to_Pillow())
        decoded = pixels(self.image(b"DeviceRGB", b"[1 0 0 1 0 0.5]", data).to_Pillow())
        # blue: v * 0.5, rounded
        expected = [(255 - r, g, int(b * 0.5 + 0.5)) for r, g, b in plain]
        self.assertEqual(decoded, expected)

    def test_cmyk_jpeg_keeps_pillows_ink_values_for_the_adobe_decode(self):
        data = jpeg("CMYK", [(200, 100, 50, 10)] * 4)
        none = pixels(self.image(b"DeviceCMYK", None, data).to_Pillow())
        adobe = pixels(self.image(b"DeviceCMYK", b"[1 0 1 0 1 0 1 0]", data).to_Pillow())
        default = pixels(self.image(b"DeviceCMYK", b"[0 1 0 1 0 1 0 1]", data).to_Pillow())
        self.assertEqual(adobe, none)
        self.assertEqual(default, none)
        # any other array is applied to the stored samples, which are 255 minus Pillow's values
        custom = pixels(self.image(b"DeviceCMYK", b"[0 1 0 1 0 1 1 0]", data).to_Pillow())
        self.assertEqual(custom, [(255 - c, 255 - m, 255 - y, k) for c, m, y, k in none])

    def test_one_component_jpeg_in_a_separation_space(self):
        data = jpeg("L", [0, 255, 0, 255])
        image = xobject_image(
            b"/Width 2 /Height 2 /ColorSpace [/Separation /Spot /DeviceRGB 6 0 R] "
            b"/BitsPerComponent 8 /Filter /DCTDecode", data,
            extra=[TINT_TO_RED_RGB])
        values = rgb_pixels(image.to_Pillow())
        self.assertEqual(values[1], (255, 0, 0))
        self.assertEqual(values[0], (255, 255, 255))

    def test_jpeg_with_the_wrong_component_count_for_a_special_space_is_an_error(self):
        data = jpeg("RGB", [(1, 2, 3)] * 4)
        image = xobject_image(
            b"/Width 2 /Height 2 /ColorSpace [/Separation /Spot /DeviceRGB 6 0 R] "
            b"/BitsPerComponent 8 /Filter /DCTDecode", data, extra=[TINT_TO_RED_RGB])
        with self.assertRaises(ImageConversionError):
            image.to_Pillow()


class SeparationTest(unittest.TestCase):

    def image(self, colorspace, data, extra=(), width=1, bits=8, decode=b""):
        return xobject_image(
            b"/Width %d /Height 1 /ColorSpace %s /BitsPerComponent %d %s" % (width, colorspace, bits, decode),
            data, extra=extra)

    def test_tint_transform_to_cmyk(self):
        # CMYK from (0 0 0 0) at tint 0 to (0 1 1 0) at tint 1. DeviceCMYK to RGB is
        # r = 1 - min(1, c + k): tint 0 white, tint 1 (255, 0, 0), tint 128/255:
        # g = b = 1 - 128/255 = 127/255 -> 127
        function = b"<< /FunctionType 2 /Domain [0 1] /C0 [0 0 0 0] /C1 [0 1 1 0] /N 1 >>"
        pil = self.image(b"[/Separation /Spot /DeviceCMYK 6 0 R]", bytes([0, 255, 128]),
                         extra=[function], width=3).to_Pillow()
        self.assertEqual(pil.mode, "P")
        self.assertEqual(rgb_pixels(pil), [(255, 255, 255), (255, 0, 0), (255, 127, 127)])

    def test_tint_is_not_shown_as_gray_and_decode_inverts_it(self):
        pil = self.image(b"[/Separation /Spot /DeviceRGB 6 0 R]", bytes([255, 0]), extra=[TINT_TO_RED_RGB],
                         width=2, decode=b"/Decode [1 0]").to_Pillow()
        self.assertEqual(rgb_pixels(pil), [(255, 255, 255), (255, 0, 0)])

    def test_two_bit_tints(self):
        # tints 0, 1/3, 2/3, 1: green = 1 - t -> 255, 170, 85, 0
        pil = self.image(b"[/Separation /Spot /DeviceRGB 6 0 R]", bytes([0b00011011]), extra=[TINT_TO_RED_RGB],
                         width=4, bits=2).to_Pillow()
        self.assertEqual(rgb_pixels(pil), [(255, 255, 255), (255, 170, 170), (255, 85, 85), (255, 0, 0)])

    def test_stitching_function(self):
        # [0, 0.5): gray 1 -> 0.5; [0.5, 1]: gray 0.5 -> 0. Tint 51/255 = 0.2 is 0.4 of the first
        # piece: 1 - 0.4 * 0.5 = 0.8 -> 204. 191/255 is 127/255 of the second: 0.5 (1 - 127/255)
        # = 64/255 -> 64. 128/255 starts the second piece with 128/255 * ... -> 127
        functions = [
            b"<< /FunctionType 3 /Domain [0 1] /Functions [7 0 R 8 0 R] /Bounds [0.5] /Encode [0 1 0 1] >>",
            b"<< /FunctionType 2 /Domain [0 1] /C0 [1] /C1 [0.5] /N 1 >>",
            b"<< /FunctionType 2 /Domain [0 1] /C0 [0.5] /C1 [0] /N 1 >>",
        ]
        pil = self.image(b"[/Separation /Spot /DeviceGray 6 0 R]", bytes([0, 51, 128, 191, 255]),
                         extra=functions, width=5).to_Pillow()
        self.assertEqual(pixels(pil.convert("L")), [255, 204, 127, 64, 0])

    def test_postscript_calculator_function(self):
        # { dup 1 exch sub exch 0.5 mul 0 }: t -> (1 - t, t / 2, 0); t = 0.4 -> (0.6, 0.2, 0)
        program = b"{ dup 1 exch sub exch 0.5 mul 0 }"
        function = stream_object(b"/FunctionType 4 /Domain [0 1] /Range [0 1 0 1 0 1]", program)
        pil = self.image(b"[/Separation /Spot /DeviceRGB 6 0 R]", bytes([102, 0]), extra=[function],
                         width=2).to_Pillow()
        self.assertEqual(rgb_pixels(pil), [(153, 51, 0), (255, 0, 0)])

    def test_unsupported_calculator_operator_is_an_error(self):
        function = stream_object(b"/FunctionType 4 /Domain [0 1] /Range [0 1 0 1 0 1]", b"{ 1 foo 0 }")
        image = self.image(b"[/Separation /Spot /DeviceRGB 6 0 R]", b"\0", extra=[function])
        with self.assertRaises(ImageConversionError):
            image.to_Pillow()

    def test_wrong_tint_transform_shape_is_an_error(self):
        function = b"<< /FunctionType 2 /Domain [0 1] /C0 [0] /C1 [1] /N 1 >>"
        image = self.image(b"[/Separation /Spot /DeviceRGB 6 0 R]", b"\0", extra=[function])
        with self.assertRaises(ImageConversionError):
            image.to_Pillow()

    def test_none_and_all_colorants_use_the_tint_transform_too(self):
        for name in (b"/None", b"/All"):
            pil = self.image(b"[/Separation " + name + b" /DeviceRGB 6 0 R]", bytes([255]),
                             extra=[TINT_TO_RED_RGB]).to_Pillow()
            self.assertEqual(rgb_pixels(pil), [(255, 0, 0)])


class DeviceNTest(unittest.TestCase):

    # samples (first input varies fastest): (0,0) white, (1,0) red, (0,1) green, (1,1) blue
    SAMPLED = stream_object(
        b"/FunctionType 0 /Domain [0 1 0 1] /Range [0 1 0 1 0 1] /Size [2 2] /BitsPerSample 8",
        bytes([255, 255, 255, 255, 0, 0, 0, 255, 0, 0, 0, 255]))
    SPACE = b"[/DeviceN [/A /B] /DeviceRGB 6 0 R]"

    def image(self, data, width, extra=None, decode=b""):
        return xobject_image(
            b"/Width %d /Height 1 /ColorSpace %s /BitsPerComponent 8 %s" % (width, self.SPACE, decode),
            data, extra=[self.SAMPLED] if extra is None else extra)

    def test_sampled_function_corners_and_interpolation(self):
        pil = self.image(bytes([0, 0, 255, 0, 0, 255, 255, 255, 128, 0]), 5).to_Pillow()
        self.assertEqual(pil.mode, "RGB")
        # halfway between white and red: green and blue 127/255 -> 127
        self.assertEqual(pixels(pil), [(255, 255, 255), (255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 127, 127)])

    def test_decode_swaps_the_inputs_range(self):
        pil = self.image(bytes([0, 0, 255, 0]), 2, decode=b"/Decode [1 0 0 1]").to_Pillow()
        # (0,0) is read as (1,0) = red and (255,0) as (0,0) = white
        self.assertEqual(pixels(pil), [(255, 0, 0), (255, 255, 255)])

    def test_four_bit_samples(self):
        data = bytes([0x00, 0xF0])  # (0 0) and (15 0) as 4 bit values
        image = xobject_image(
            b"/Width 2 /Height 1 /ColorSpace %s /BitsPerComponent 4" % self.SPACE, data,
            extra=[self.SAMPLED])
        self.assertEqual(pixels(image.to_Pillow()), [(255, 255, 255), (255, 0, 0)])

    def test_wrong_number_of_inputs_is_an_error(self):
        image = xobject_image(
            b"/Width 1 /Height 1 /ColorSpace [/DeviceN [/A /B /C] /DeviceRGB 6 0 R] /BitsPerComponent 8",
            bytes(3), extra=[self.SAMPLED])
        with self.assertRaises(ImageConversionError):
            image.to_Pillow()

    def test_short_sample_data_is_an_error(self):
        function = stream_object(
            b"/FunctionType 0 /Domain [0 1] /Range [0 1 0 1 0 1] /Size [2] /BitsPerSample 8", bytes(5))
        image = xobject_image(
            b"/Width 1 /Height 1 /ColorSpace [/DeviceN [/A] /DeviceRGB 6 0 R] /BitsPerComponent 8",
            b"\0", extra=[function])
        with self.assertRaises(ImageConversionError):
            image.to_Pillow()

    def test_one_colorant_deviceN_is_a_palette_image(self):
        pil = xobject_image(
            b"/Width 2 /Height 1 /ColorSpace [/DeviceN [/A] /DeviceRGB 6 0 R] /BitsPerComponent 8",
            bytes([0, 255]), extra=[TINT_TO_RED_RGB]).to_Pillow()
        self.assertEqual(pil.mode, "P")
        self.assertEqual(rgb_pixels(pil), [(255, 255, 255), (255, 0, 0)])


class LabTest(unittest.TestCase):

    def lab(self, data, width=1, colorspace=LAB, extra=()):
        return xobject_image(
            b"/Width %d /Height 1 /ColorSpace %s /BitsPerComponent 8" % (width, colorspace), data,
            extra=extra).to_Pillow()

    def test_white_black_and_gray(self):
        # L = 100 * 255 / 255, a = -128 + 128 = 0, b = 0: Y = 1 is white; L = 0 is black;
        # L = 128 / 255 * 100 = 50.196: M = 0.57066, Y = M^3 = 0.18584, sRGB gamma:
        # 1.055 * 0.18584^(1 / 2.4) - 0.055 = 0.4682 -> 119
        pil = self.lab(bytes([255, 128, 128, 0, 128, 128, 128, 128, 128]), 3)
        self.assertEqual(pil.mode, "RGB")
        self.assertEqual(pixels(pil), [(255, 255, 255), (0, 0, 0), (119, 119, 119)])

    def test_chroma(self):
        # worked with the formulas of 8.6.5.4 and the D50 matrix: L = 50.196 and
        # a = 127 -> (255, 0, 127); a = -128 -> (0, 156, 116); b = 127 -> (142, 118, 0)
        pil = self.lab(bytes([128, 255, 128, 128, 0, 128, 128, 128, 255]), 3)
        self.assertEqual(pixels(pil), [(255, 0, 127), (0, 156, 116), (142, 118, 0)])

    def test_default_range_is_minus_100_to_100(self):
        # a = -100 + v / 255 * 200: v = 255 gives +100, white needs a = b = 0 which no byte gives
        space = b"[/Lab << /WhitePoint [0.9642 1 0.8249] >>]"
        pil = self.lab(bytes([255, 128, 128]), colorspace=space)
        # a = b = 0.39: within one level of white
        for value in pixels(pil)[0]:
            self.assertGreaterEqual(value, 253)

    def test_lab_as_indexed_base(self):
        pil = xobject_image(
            b"/Width 2 /Height 1 /ColorSpace [/Indexed " + LAB + b" 1 <FF8080 008080>] /BitsPerComponent 8",
            bytes([0, 1])).to_Pillow()
        self.assertEqual(pil.mode, "P")
        self.assertEqual(rgb_pixels(pil), [(255, 255, 255), (0, 0, 0)])

    def test_invalid_lab_is_an_error(self):
        for space in (b"[/Lab]", b"[/Lab << /Range [-128 127 -128 127] >>]",
                      b"[/Lab << /WhitePoint [0.9 2 0.8] >>]"):
            with self.subTest(space=space), self.assertRaises(ImageConversionError):
                self.lab(bytes(3), colorspace=space)


class IndexedBaseTest(unittest.TestCase):

    def test_cmyk_base_gives_rgb_entries(self):
        # (0 0 0 0) is white, (255 0 0 0) cyan: r = 1 - min(1, 1 + 0) = 0, (0 0 0 255) black
        lookup = b"<00000000 FF000000 000000FF>"
        pil = xobject_image(
            b"/Width 3 /Height 1 /ColorSpace [/Indexed /DeviceCMYK 2 " + lookup + b"] /BitsPerComponent 8",
            bytes([0, 1, 2])).to_Pillow()
        self.assertEqual(pil.mode, "P")
        self.assertEqual(rgb_pixels(pil), [(255, 255, 255), (0, 255, 255), (0, 0, 0)])

    def test_separation_base(self):
        pil = xobject_image(
            b"/Width 2 /Height 1 /ColorSpace [/Indexed [/Separation /S /DeviceRGB 6 0 R] 1 <00FF>] "
            b"/BitsPerComponent 8", bytes([0, 1]), extra=[TINT_TO_RED_RGB]).to_Pillow()
        self.assertEqual(rgb_pixels(pil), [(255, 255, 255), (255, 0, 0)])

    def test_rgb_and_gray_palettes_are_unchanged(self):
        pil = xobject_image(
            b"/Width 2 /Height 1 /ColorSpace [/Indexed /DeviceRGB 1 <0A141E 28323C>] /BitsPerComponent 8",
            bytes([1, 0])).to_Pillow()
        self.assertEqual(pil.getpalette()[:6], [10, 20, 30, 40, 50, 60])
        self.assertEqual(pixels(pil), [1, 0])

    def test_indexed_base_that_is_indexed_is_an_error(self):
        image = xobject_image(
            b"/Width 1 /Height 1 /ColorSpace [/Indexed [/Indexed /DeviceRGB 0 <000000>] 0 <00>] "
            b"/BitsPerComponent 8", b"\0")
        with self.assertRaises(ImageConversionError):
            image.to_Pillow()


class ColorSpaceResolutionTest(unittest.TestCase):

    def test_named_resource_for_an_inline_image(self):
        space = ['Separation', 'Spot', 'DeviceRGB',
                 {'FunctionType': 2, 'Domain': [0, 1], 'C0': [1, 1, 1], 'C1': [1, 0, 0], 'N': 1}]
        images = inline_images(b"/W 2 /H 1 /CS /Cs1 /BPC 8", bytes([0, 255]))
        pil = images[0].to_Pillow(resources={'ColorSpace': {'Cs1': space}})
        self.assertEqual(rgb_pixels(pil), [(255, 255, 255), (255, 0, 0)])

    def test_resource_may_rename_a_family_name(self):
        images = inline_images(b"/W 1 /H 1 /CS /Lab /BPC 8", b"\x80")
        pil = images[0].to_Pillow(resources={'ColorSpace': {'Lab': 'DeviceGray'}})
        self.assertEqual(pixels(pil), [128])

    def test_unknown_name_is_an_error(self):
        images = inline_images(b"/W 1 /H 1 /CS /Cs1 /BPC 8", b"\0")
        for resources in (None, {}, {'ColorSpace': {}}):
            with self.subTest(resources=resources), self.assertRaises(ImageConversionError):
                images[0].to_Pillow(resources=resources)

    def test_a_name_that_names_itself_is_an_error(self):
        images = inline_images(b"/W 1 /H 1 /CS /Cs1 /BPC 8", b"\0")
        with self.assertRaises(ImageConversionError):
            images[0].to_Pillow(resources={'ColorSpace': {'Cs1': 'Cs1'}})

    def test_iccbased_with_a_lab_alternate(self):
        icc = stream_object(
            b"/N 3 /Alternate " + LAB, b"")
        pil = xobject_image(
            b"/Width 1 /Height 1 /ColorSpace [/ICCBased 6 0 R] /BitsPerComponent 8",
            bytes([255, 128, 128]), extra=[icc]).to_Pillow()
        self.assertEqual(pixels(pil), [(255, 255, 255)])

    def test_iccbased_without_alternate_and_unparametrised_cal_spaces_are_devices(self):
        icc = stream_object(b"/N 4", b"")
        pil = xobject_image(
            b"/Width 1 /Height 1 /ColorSpace [/ICCBased 6 0 R] /BitsPerComponent 8", bytes(4),
            extra=[icc]).to_Pillow()
        self.assertEqual(pil.mode, "CMYK")
        # a Cal space without usable parameters is still read as the device space
        for space in (b"[/CalRGB << >>]", b"[/CalRGB << /WhitePoint [0.95 2 1.09] >>]", b"[/CalRGB]", b"/CalRGB"):
            pil = xobject_image(
                b"/Width 1 /Height 1 /ColorSpace " + space + b" /BitsPerComponent 8",
                bytes([1, 2, 3])).to_Pillow()
            self.assertEqual((pil.mode, pixels(pil)), ("RGB", [(1, 2, 3)]), space)

    def test_unsupported_spaces_are_errors(self):
        for space in (b"/Pattern", b"[/Pattern /DeviceRGB]", b"[/Foo]", b"/Lab", b"[/Separation /S]",
                      b"[/Indexed /DeviceRGB 300 <00>]", b"[/ICCBased 6 0 R]"):
            with self.subTest(space=space), self.assertRaises(ImageConversionError):
                xobject_image(b"/Width 1 /Height 1 /ColorSpace " + space + b" /BitsPerComponent 8",
                              bytes(3), extra=[stream_object(b"/N 2", b"")]).to_Pillow()

    def test_colorspace_nesting_is_bounded(self):
        space = ['DeviceRGB']
        for _ in range(50):
            space = ['Indexed', space, 0, b'\0\0\0']
        with self.assertRaises(ImageConversionError):
            resolve_colorspace(space)
        deep = ['Separation', 'S', 'DeviceGray', None]
        for _ in range(50):
            deep = ['Separation', 'S', deep, {'FunctionType': 2, 'Domain': [0, 1], 'N': 1}]
        with self.assertRaises(ImageConversionError):
            resolve_colorspace(deep)


class FunctionTest(unittest.TestCase):

    def calculator(self, program, inputs, outputs=1, domain=None):
        domain = domain or [0, 100] * len(inputs)
        function = parse_function(Stream({
            'FunctionType': 4, 'Domain': domain, 'Range': [-1000, 1000] * outputs, 'Length': len(program)},
            program))
        return function(inputs)

    def test_arithmetic_and_stack_operators(self):
        cases = [
            (b"{ 3 add }", [4], [7]),
            (b"{ 3 sub 2 mul }", [4], [2]),
            (b"{ 2 div }", [5], [2.5]),
            (b"{ 2 idiv }", [7], [3]),
            (b"{ -7 3 idiv }", [1], [-2]),
            (b"{ 3 mod }", [8], [2]),
            (b"{ 2 exp }", [3], [9]),
            (b"{ sqrt }", [16], [4]),
            (b"{ neg abs }", [5], [5]),
            (b"{ 2.5 floor }", [0], [2]),
            (b"{ 2.5 ceiling }", [0], [3]),
            (b"{ 2.5 round }", [0], [3]),
            (b"{ -2.5 truncate }", [0], [-2]),
            (b"{ 3.9 cvi }", [0], [3]),
            (b"{ 90 sin }", [0], [1]),
            (b"{ 1 1 atan }", [0], [45]),
            (b"{ 1 2 3 3 1 roll }", [0], [2]),  # 0 1 2 3 -> 0 3 1 2: top is 2
            (b"{ 5 6 1 index }", [0], [5]),
            (b"{ 7 1 copy add }", [0], [14]),
            (b"{ 1 2 exch pop }", [0], [2]),
            (b"{ 3 gt { 10 } { 20 } ifelse }", [5], [10]),
            (b"{ 3 gt { 10 } { 20 } ifelse }", [2], [20]),
            (b"{ dup 3 lt { 100 add } if }", [2], [102]),
            (b"{ dup 3 lt { 100 add } if }", [5], [5]),
            (b"{ 1 and }", [5], [1]),
            (b"{ 3 bitshift }", [1], [8]),
            (b"{ pop -1 -1 bitshift 0 gt { 1 } { 0 } ifelse }", [0], [1]),  # zero bits are shifted in
            (b"{ pop 1 31 bitshift 0 lt { 1 } { 0 } ifelse }", [0], [1]),  # 32 bit wrap around
            (b"{ 2 eq { 1 } { 0 } ifelse }", [2], [1]),
            (b"{ true false or { 1 } { 0 } ifelse }", [0], [1]),
        ]
        for program, inputs, expected in cases:
            with self.subTest(program=program, inputs=inputs):
                self.assertEqual(self.calculator(program, inputs), expected)

    def test_calculator_errors_are_conversion_errors(self):
        for program in (b"{ 0 div }", b"{ pop pop }", b"{ -1 sqrt }", b"{ 1000000 { }", b"1 2 add",
                        b"{ 1 2 } {", b"{ 1000 1000 roll }", b"{ 5 index }", b"{ 100000 copy }",
                        b"{ 0 ln }", b"{ 1 { 1 } if }", b"{ 999999 999999 exp }"):
            with self.subTest(program=program), self.assertRaises(ImageConversionError):
                self.calculator(program, [1])

    def test_repeated_squaring_does_not_grow_without_bound(self):
        # 3 squared 40 times is 3^(2^40) as an integer; as a real it overflows to an error
        for program in (b"{ 3 " + b"dup mul " * 40 + b"pop }", b"{ 3 " + b"dup add " * 2000 + b"pop }"):
            with self.subTest(program=program[:20]):
                try:
                    self.calculator(program, [0], domain=[0, 1])
                except ImageConversionError:
                    pass

    def test_blocks_are_not_numbers(self):
        for program in (b"{ pop {1} 2000000000 mul pop 0 }", b"{ pop {1} {1} add pop 0 }", b"{ {1} neg }",
                        b"{ pop {1} dup eq pop 0 }"):
            with self.subTest(program=program), self.assertRaises(ImageConversionError):
                self.calculator(program, [0.5], domain=[0, 1])

    def test_duplicated_blocks_cannot_run_without_bound(self):
        # every layer runs the block of the layer below it twice (2 copy, if, if): 2^25 steps
        body = b"1 pop"
        for _ in range(25):
            body = b"true { " + body + b" } 2 copy if if"
        with self.assertRaises(ImageConversionError):
            self.calculator(b"{ pop " + body + b" 0 }", [0], domain=[0, 1])
        # a small one still runs: 2^3 executions of 1 pop
        body = b"1 pop"
        for _ in range(3):
            body = b"true { " + body + b" } 2 copy if if"
        self.assertEqual(self.calculator(b"{ pop " + body + b" 7 }", [0], domain=[0, 1]), [7])

    def test_component_counts_are_bounded(self):
        names = " ".join("/N%d" % i for i in range(300))
        image = xobject_image(
            b"/Width 1 /Height 1 /ColorSpace [/DeviceN [" + names.encode() + b"] /DeviceGray 6 0 R] "
            b"/BitsPerComponent 8", bytes(300),
            extra=[stream_object(b"/FunctionType 4 /Domain [" + b"0 1 " * 300 + b"] /Range [0 1]", b"{ pop 0 }")])
        with self.assertRaises(ImageConversionError):
            image.to_Pillow()

    def test_calculator_size_and_nesting_are_bounded(self):
        with self.assertRaises(ImageConversionError):
            self.calculator(b"{ " + b"1 " * 5000 + b"}", [1])
        with self.assertRaises(ImageConversionError):
            self.calculator(b"{ " + b"true { " * 100 + b"1 " + b"} if " * 100 + b"}", [1])
        # a long program that is legal runs in time proportional to its length
        self.assertEqual(self.calculator(b"{ " + b"1 add " * 1500 + b"}", [0], domain=[0, 1]), [1000])

    def test_exponential_function(self):
        function = parse_function({'FunctionType': 2, 'Domain': [0, 1], 'C0': [0, 1], 'C1': [1, 0], 'N': 2})
        self.assertEqual(function([0.5]), [0.25, 0.75])
        # the input is clipped to the domain
        self.assertEqual(function([7]), [1, 0])
        with self.assertRaises(ImageConversionError):
            parse_function({'FunctionType': 2, 'Domain': [-1, 1], 'N': 0.5})

    def test_range_must_match_the_outputs(self):
        for kind in ({'FunctionType': 2, 'Domain': [0, 1], 'C0': [0, 0, 0], 'C1': [1, 1, 1], 'N': 1,
                      'Range': [0, 1]},):
            with self.assertRaises(ImageConversionError):
                parse_function(kind)

    def sampled(self, samples, order=None, size=None, bits=8, extra=None):
        size = len(samples) if size is None else size
        dictionary = {'FunctionType': 0, 'Domain': [0, 1], 'Range': [0, 1], 'Size': [size],
                      'BitsPerSample': bits, 'Length': len(samples)}
        if order is not None:
            dictionary['Order'] = order
        dictionary.update(extra or {})
        return parse_function(Stream(dictionary, bytes(samples)))

    def test_cubic_sampled_function_is_read_as_linear_and_says_so(self):
        # ISO 32000-1, 7.10.2 does not define the spline: Order 3 interpolates linearly, once
        # per distinct function the log says so, and the function reports it
        samples = [0, 100, 40, 255, 17]
        with self.assertLogs("pdfreader.colorspaces", level="WARNING") as logged:
            cubic = self.sampled(samples, order=3)
            self.sampled(samples, order=3)  # the same function again: no second message
        self.assertEqual(len(logged.records), 1)
        self.assertIn("Order 3", logged.output[0])
        self.assertTrue(cubic.cubic_ignored)
        linear = self.sampled(samples, order=1)
        self.assertFalse(linear.cubic_ignored)
        for x in (0, 0.1, 0.3, 0.5, 0.77, 1):
            self.assertEqual(cubic([x]), linear([x]))

    def test_cubic_with_two_samples_is_linear_and_silent(self):
        with self.assertRaises(AssertionError):  # assertLogs fails when nothing is logged
            with self.assertLogs("pdfreader.colorspaces", level="WARNING"):
                function = self.sampled([0, 255], order=3)
        self.assertFalse(function.cubic_ignored)
        self.assertEqual(function([0.5]), [127.5 / 255])

    def test_sampled_function_passes_through_every_sample(self):
        # inputs of the sample positions return the stored samples (Decode defaults to Range)
        samples = [3, 250, 0, 77, 255, 128, 9]
        function = self.sampled(samples)
        top = len(samples) - 1
        for i, value in enumerate(samples):
            self.assertAlmostEqual(function([i / top])[0], value / 255.0, places=12)

    def test_sampled_function_is_bounded_by_its_neighbours_and_monotone(self):
        # linear interpolation never leaves the two samples it is between and keeps a monotone
        # table monotone, whatever Order the dictionary asks for
        samples = [0, 5, 5, 60, 200, 255]
        for order in (None, 1, 3):
            function = self.sampled(samples, order=order)
            previous = -1.0
            for step in range(0, 101):
                y = function([step / 100.0])[0]
                position = step / 100.0 * (len(samples) - 1)
                low = samples[int(position)] / 255.0
                high = samples[min(int(position) + 1, len(samples) - 1)] / 255.0
                self.assertTrue(low - 1e-12 <= y <= high + 1e-12)
                self.assertGreaterEqual(y, previous)
                previous = y

    def test_sampled_function_clips_inputs_and_outputs(self):
        function = self.sampled([0, 255], extra={'Decode': [-1, 2]})
        self.assertEqual(function([-5]), [0.0])   # the Range 0..1 limits the decoded -1
        self.assertEqual(function([7]), [1.0])    # 2 limited to 1

    def test_stitching_function_bounds(self):
        sub = {'FunctionType': 2, 'Domain': [0, 1], 'C0': [0], 'C1': [10], 'N': 1}
        function = parse_function({'FunctionType': 3, 'Domain': [0, 4], 'Functions': [sub, sub],
                                   'Bounds': [1], 'Encode': [0, 1, 1, 0]})
        # [0, 1) -> 0..1, [1, 4] -> encoded 1..0
        self.assertEqual(function([0.5]), [5])
        self.assertEqual(function([1]), [10])
        self.assertEqual(function([4]), [0])
        self.assertEqual(function([2.5]), [5])

    def test_stitching_depth_is_bounded(self):
        function = {'FunctionType': 2, 'Domain': [0, 1], 'N': 1}
        for _ in range(100):
            function = {'FunctionType': 3, 'Domain': [0, 1], 'Functions': [function], 'Bounds': [],
                        'Encode': [0, 1]}
        with self.assertRaises(ImageConversionError):
            parse_function(function)

    def test_sampled_function_with_odd_sample_sizes(self):
        # one input, 12 bit samples 0x000 0x800 0xFFF, outputs decoded to [0, 10]
        data = bytes([0x00, 0x08, 0x00, 0xFF, 0xFF])  # 000 800 FFF packed without padding
        function = parse_function(Stream({
            'FunctionType': 0, 'Domain': [0, 1], 'Range': [0, 10], 'Size': [3], 'BitsPerSample': 12,
            'Length': len(data)}, data))
        self.assertAlmostEqual(function([0])[0], 0)
        self.assertAlmostEqual(function([0.5])[0], 10 * 0x800 / 4095)
        self.assertAlmostEqual(function([1])[0], 10)
        self.assertAlmostEqual(function([0.25])[0], 10 * 0x800 / 4095 / 2)

    def test_unsupported_function_types_and_values(self):
        for obj in ({'FunctionType': 9, 'Domain': [0, 1]}, {'FunctionType': 2}, {'Domain': [0, 1]},
                    {'FunctionType': 2, 'Domain': [0, float('nan')], 'N': 1}, 5, None):
            with self.subTest(obj=obj), self.assertRaises(ImageConversionError):
                parse_function(obj)


class GuardTest(unittest.TestCase):

    def assert_rejected_cheaply(self, image):
        tracemalloc.start()
        try:
            with self.assertRaises(ImageConversionError):
                image.to_Pillow()
            peak = tracemalloc.get_traced_memory()[1]
        finally:
            tracemalloc.stop()
        self.assertLess(peak, 8 * 1024 * 1024)

    def test_huge_declared_sizes_are_rejected_before_allocating(self):
        for colorspace in (LAB, b"[/Separation /S /DeviceRGB 6 0 R]", b"[/Indexed /DeviceCMYK 1 <0000000000000000>]"):
            with self.subTest(colorspace=colorspace):
                self.assert_rejected_cheaply(xobject_image(
                    b"/Width 30000 /Height 30000 /ColorSpace " + colorspace + b" /BitsPerComponent 8",
                    b"\0\0\0", extra=[TINT_TO_RED_RGB]))

    def test_many_distinct_colors_are_converted(self):
        # a 256 x 64 image of 16384 distinct Lab colours converts in one go
        data = bytes(value for y in range(64) for x in range(256) for value in (y * 4, x, 128))
        pil = xobject_image(
            b"/Width 256 /Height 64 /ColorSpace %s /BitsPerComponent 8" % LAB, data).to_Pillow()
        self.assertEqual(pil.size, (256, 64))
        self.assertGreater(len(set(zip(*[iter(pil.tobytes())] * 3))), 1000)


class CCITTColumnsTest(unittest.TestCase):
    """ CCITT rows are Columns wide, the image is Width wide """

    # Group 4, 16 columns, two rows. Row 1: 4 white, 4 black, 8 white: horizontal mode (001),
    # white run 4 (1011), black run 4 (011), then V0 (1) to the end of the all white reference row.
    # Row 2 repeats row 1 with V0 at the changes 4, 8 and the end of the row: 111.
    BITS = "001" "1011" "011" "1" "111"

    def image(self, width, columns, rows=2):
        data = int(self.BITS.ljust(-(-len(self.BITS) // 8) * 8, "0"), 2).to_bytes(-(-len(self.BITS) // 8), "big")
        return xobject_image(
            b"/Width %d /Height %d /ColorSpace /DeviceGray /BitsPerComponent 1 /Filter /CCITTFaxDecode "
            b"/DecodeParms << /K -1 /Columns %d /Rows %d >>" % (width, rows, columns, rows), data)

    def test_columns_equal_to_width(self):
        pil = self.image(16, 16).to_Pillow()
        self.assertEqual(pil.mode, "1")
        self.assertEqual(pil.tobytes(), b"\xf0\xff\xf0\xff")

    def test_wider_rows_are_cut_to_the_width(self):
        pil = self.image(8, 16).to_Pillow()
        self.assertEqual(pil.size, (8, 2))
        self.assertEqual(pil.tobytes(), b"\xf0\xf0")
        # 12 pixels: the last four are white
        pil = self.image(12, 16).to_Pillow()
        access = pil.load()
        self.assertEqual([access[x, 1] for x in range(12)], [255] * 4 + [0] * 4 + [255] * 4)

    def test_narrower_rows_are_an_error(self):
        with self.assertRaises(ImageConversionError):
            self.image(24, 16).to_Pillow()

    def test_mask_with_wider_rows_and_inverted_decode(self):
        image = xobject_image(
            b"/Width 8 /Height 2 /ImageMask true /Decode [1 0] /Filter /CCITTFaxDecode "
            b"/DecodeParms << /K -1 /Columns 16 /Rows 2 >>",
            int("00110110111111" + "0" * 2, 2).to_bytes(2, "big"))
        self.assertEqual(image.to_Pillow().tobytes(), b"\x0f\x0f")

    def test_non_integer_columns_are_an_error(self):
        image = xobject_image(
            b"/Width 8 /Height 1 /ColorSpace /DeviceGray /BitsPerComponent 1 /Filter /CCITTFaxDecode "
            b"/DecodeParms << /K -1 /Columns (x) >>", b"\x80")
        with self.assertRaises(ImageConversionError):
            image.to_Pillow()


if __name__ == "__main__":
    unittest.main()


# sRGB primaries adapted to D50 (the profile connection space white), gamma 2.2
SRGB_LIKE = (b"/WhitePoint [0.9642 1 0.8249] /Gamma [2.2 2.2 2.2] "
             b"/Matrix [0.4361 0.2225 0.0139 0.3851 0.7169 0.0971 0.1431 0.0606 0.7141]")
D50 = b"/WhitePoint [0.96422 1 0.82521]"


class CalibratedSpaceTest(unittest.TestCase):
    """ CalGray and CalRGB (ISO 32000-1, 8.6.5.2-3) approximated in sRGB; formulas in doc/images.rst """

    def convert(self, space, samples, width=1):
        return xobject_image(
            b"/Width %d /Height 1 /ColorSpace %s /BitsPerComponent 8" % (width, space),
            bytes(samples)).to_Pillow()

    def assertClose(self, actual, expected, tolerance=1):
        self.assertEqual(len(actual), len(expected))
        for a, e in zip(actual, expected):
            self.assertTrue(all(abs(x - y) <= tolerance for x, y in zip(a, e)), (actual, expected))

    def test_calgray_with_gamma_one_is_the_srgb_encoding_of_the_luminance(self):
        # A = 0, 1/255, 128/255, 1: the sRGB curve of A, here
        #   1.055 * (1 / 255) ** (1 / 2.4) - 0.055 = 0.0498 -> 13
        #   1.055 * 0.50196 ** (1 / 2.4) - 0.055 = 0.7364 -> 188
        gray = self.convert(b"[/CalGray << /WhitePoint [0.9505 1 1.089] >>]", [0, 1, 128, 255], 4)
        self.assertEqual(gray.mode, "P")
        self.assertEqual(pixels(gray.convert("RGB")), [(0, 0, 0), (13, 13, 13), (188, 188, 188), (255, 255, 255)])

    def test_calgray_with_the_srgb_gamma_is_close_to_the_device_gray(self):
        # 128 / 255 = 0.502 -> 0.502 ** 2.2 = 0.2193 -> 1.055 * 0.2193 ** (1 / 2.4) - 0.055 = 0.5063 -> 129;
        # sRGB is gamma 2.2 with a linear toe: the dark end is darker by up to 9, above 90 it is within 1
        space = b"[/CalGray << /WhitePoint [0.9505 1 1.089] /Gamma 2.2 >>]"
        pil = self.convert(space, range(0, 256, 5), 52)
        for position, (r, g, b) in enumerate(pixels(pil.convert("RGB"))):
            self.assertEqual(r, g)
            self.assertEqual(g, b)
            self.assertLessEqual(abs(r - position * 5), 9 if position < 18 else 1, position)
        self.assertEqual(pixels(self.convert(space, [128]).convert("RGB")), [(129, 129, 129)])

    def test_calgray_is_monotone_and_keeps_black_and_white(self):
        for gamma in (b"0.5", b"1", b"1.8", b"2.2", b"5", b"100"):
            pil = self.convert(b"[/CalGray << /WhitePoint [0.9505 1 1.089] /Gamma %s >>]" % gamma,
                               range(256), 256)
            values = [p[0] for p in pixels(pil.convert("RGB"))]
            self.assertEqual((values[0], values[255]), (0, 255), gamma)
            self.assertEqual(values, sorted(values), gamma)

    def test_calgray_decode_and_clamping(self):
        # Decode [1 0] inverts: 0 -> 1 -> white
        pil = xobject_image(b"/Width 2 /Height 1 /ColorSpace [/CalGray << /WhitePoint [0.9505 1 1.089] >>]"
                            b" /BitsPerComponent 8 /Decode [1 0]", bytes([0, 255])).to_Pillow()
        self.assertEqual(pixels(pil.convert("RGB")), [(255, 255, 255), (0, 0, 0)])
        # Decode [0 3]: values beyond 1 are limited
        pil = xobject_image(b"/Width 2 /Height 1 /ColorSpace [/CalGray << /WhitePoint [0.9505 1 1.089] >>]"
                            b" /BitsPerComponent 8 /Decode [0 3]", bytes([255, 255])).to_Pillow()
        self.assertEqual(pixels(pil.convert("RGB")), [(255, 255, 255)] * 2)

    def test_calrgb_identity_matrix_gamma_one_d50_white(self):
        # XYZ = (0.5, 0.5, 0.5) of the D50 white point; linear sRGB = 0.5 * row sums
        # (1.02637, 0.97083, 1.24820) = (0.51319, 0.48541, 0.62410) -> sRGB bytes 190, 185, 207
        # XYZ = (1, 1, 1): linear (1.026, 0.971, 1.248) -> clipped to (1, 0.971, 1) -> (255, 252, 255)
        pil = self.convert(b"[/CalRGB << " + D50 + b" >>]", [128, 128, 128, 255, 255, 255, 0, 0, 0], 3)
        self.assertEqual(pil.mode, "RGB")
        # 128 / 255 is a little above 0.5: allow 2
        self.assertClose(pixels(pil), [(190, 185, 207), (255, 252, 255), (0, 0, 0)], 2)

    def test_calrgb_srgb_like_parameters(self):
        pil = self.convert(b"[/CalRGB << " + SRGB_LIKE + b" >>]", [255, 0, 0, 0, 255, 0, 0, 0, 255,
                                                                      255, 255, 255, 128, 128, 128, 0, 0, 0], 6)
        self.assertClose(pixels(pil), [(255, 0, 0), (0, 255, 0), (0, 0, 255), (255, 255, 255),
                                       (128, 128, 128), (0, 0, 0)], 3)

    def test_calrgb_white_point_is_white_and_black_is_black(self):
        for white in (b"[0.9505 1 1.089]", b"[0.9642 1 0.8249]", b"[0.5 1 2]"):
            matrix = b"[0.4361 0.2225 0.0139 0.3851 0.7169 0.0971 0.1431 0.0606 0.7141]"
            # the sum of the matrix columns is the white point only when the two agree: scale it
            wx, wy, wz = [float(v) for v in white[1:-1].split()]
            columns = [float(v) for v in matrix[1:-1].split()]
            sums = [sum(columns[i::3]) for i in range(3)]
            scaled = b"[" + b" ".join(b"%.6f" % (v * (wx, wy, wz)[i % 3] / sums[i % 3])
                                      for i, v in enumerate(columns)) + b"]"
            pil = self.convert(b"[/CalRGB << /WhitePoint " + white + b" /Matrix " + scaled + b" >>]",
                               [255, 255, 255, 0, 0, 0], 2)
            self.assertClose(pixels(pil), [(255, 255, 255), (0, 0, 0)], 1)

    def test_calrgb_gamma_is_applied_per_component(self):
        # with the sRGB-like matrix red comes from the first component: its gamma 1 keeps
        # 128 / 255 (linear 0.5 -> 188), gamma 2.2 darkens it
        gray = [128, 128, 128]
        linear = pixels(self.convert(b"[/CalRGB " + b"<< /WhitePoint [0.9642 1 0.8249] /Gamma [1 1 1] "
                                     b"/Matrix [0.4361 0.2225 0.0139 0.3851 0.7169 0.0971 0.1431 0.0606 0.7141] >>]",
                                     gray))[0]
        encoded = pixels(self.convert(b"[/CalRGB << " + SRGB_LIKE + b" >>]", gray))[0]
        self.assertClose([linear], [(188, 188, 188)], 2)
        self.assertClose([encoded], [(129, 129, 129)], 2)
        mixed = pixels(self.convert(b"[/CalRGB << /WhitePoint [0.9642 1 0.8249] /Gamma [2.2 1 1] "
                                    b"/Matrix [0.4361 0.2225 0.0139 0.3851 0.7169 0.0971 0.1431 0.0606 0.7141] >>]",
                                    gray))[0]
        # the red channel is made almost entirely of the first component, so it follows its gamma
        self.assertLess(mixed[0], linear[0])
        self.assertLess(abs(mixed[0] - encoded[0]), 3)

    def test_calrgb_output_always_stays_in_range(self):
        # a wild matrix and white point, tiny and huge gammas, out of range inputs: bytes, never an
        # error or NaN
        space = CalRGBSpace([1e-300, 1.0, 1e300], [1e-9, 1e9, 1e300],
                            [1e308, -1e308, 1e308, -1e308, 1e308, -1e308, 1e308, 1e308, -1e308])
        values = (-5.0, 0.0, 1e-300, 0.5, 1.0, 7.0)
        for a in values:
            for b in values:
                for c in values:
                    self.assertTrue(all(0 <= v <= 255 and v == int(v) for v in space.to_rgb([a, b, c])))
        gray = CalGraySpace([1.0, 1.0, 1.0], 1e300)
        self.assertEqual([gray.to_rgb([v]) for v in (-1, 0, 1, 9)],
                         [(0, 0, 0), (0, 0, 0), (255, 255, 255), (255, 255, 255)])

    def test_invalid_parameters_fall_back_to_the_device_space(self):
        for params in (b"/WhitePoint [0 1 1]", b"/WhitePoint [1 1]", b"/WhitePoint [1 1 1] /Gamma [0 1 1]",
                       b"/WhitePoint [1 1 1] /Gamma [1 -1 1]", b"/WhitePoint [1 1 1] /Matrix [1 2 3]",
                       b"/WhitePoint [1 1 1] /Gamma (x)"):
            with self.subTest(params=params):
                pil = self.convert(b"[/CalRGB << " + params + b" >>]", [10, 20, 30])
                self.assertEqual(pixels(pil), [(10, 20, 30)])
        for params in (b"/Gamma 0", b"/Gamma -2", b"/WhitePoint [1 1 1] /Gamma 0", b"/WhitePoint [1 0.5 1]"):
            with self.subTest(params=params):
                pil = self.convert(b"[/CalGray << " + params + b" >>]", [10])
                self.assertEqual(pixels(pil), [10])

    def test_cal_spaces_as_bases_and_alternates(self):
        pil = xobject_image(
            b"/Width 2 /Height 1 /BitsPerComponent 8 /ColorSpace [/Indexed [/CalRGB << " + SRGB_LIKE +
            b" >>] 1 <FF000000FF00>]", b"\x00\x01").to_Pillow()
        self.assertClose(pixels(pil.convert("RGB")), [(255, 0, 0), (0, 255, 0)], 3)
        pil = xobject_image(
            b"/Width 2 /Height 1 /BitsPerComponent 8 /ColorSpace [/Separation /Gray [/CalGray << "
            b"/WhitePoint [0.9505 1 1.089] /Gamma 2.2 >>] 6 0 R]", bytes([0, 255]),
            extra=[b"<< /FunctionType 2 /Domain [0 1] /C0 [0] /C1 [1] /N 1 >>"]).to_Pillow()
        self.assertClose(pixels(pil.convert("RGB")), [(0, 0, 0), (255, 255, 255)], 0)

    def test_jpeg_in_a_cal_space(self):
        data = jpeg("L", [128] * 4)
        image = xobject_image(
            b"/Width 2 /Height 2 /Filter /DCTDecode /BitsPerComponent 8 /ColorSpace "
            b"[/CalGray << /WhitePoint [0.9505 1 1.089] /Gamma 2.2 >>]", data)
        # 128 / 255 ** 2.2 is 129 as above
        self.assertEqual(pixels(image.to_Pillow().convert("RGB"))[0], (129, 129, 129))

    def test_cal_spaces_are_not_the_alternate_of_an_icc_space(self):
        icc = stream_object(b"/N 3 /Alternate [/CalRGB << " + D50 + b" >>]", b"")
        pil = xobject_image(b"/Width 1 /Height 1 /ColorSpace [/ICCBased 6 0 R] /BitsPerComponent 8",
                            bytes([1, 2, 3]), extra=[icc]).to_Pillow()
        self.assertEqual(pixels(pil), [(1, 2, 3)])


class ICCRangeTest(unittest.TestCase):

    def convert(self, profile, samples, width, extra=b"", components=3):
        return xobject_image(
            b"/Width %d /Height 1 /ColorSpace [/ICCBased 6 0 R] /BitsPerComponent 8 %s" % (width, extra),
            bytes(samples), extra=[stream_object(profile, b"")]).to_Pillow()

    def test_gray_values_are_limited_to_the_range(self):
        # Range [0.5 1], Decode [0 1]: 0 -> 0.5 -> 0, 191 / 255 = 0.749 -> (0.749 - 0.5) / 0.5 = 0.498 -> 127
        pil = self.convert(b"/N 1 /Range [0.5 1]", [0, 191, 255], 3, b"/Decode [0 1]")
        self.assertEqual(pixels(pil.convert("RGB")), [(0, 0, 0), (127, 127, 127), (255, 255, 255)])

    def test_the_default_decode_is_the_range(self):
        # Range [0 2] x3: the default Decode [0 2], sample 128 is 1.0039, limited to 2, i.e. 1: stays 128..255
        pil = self.convert(b"/N 3 /Range [0 2 0 2 0 2]", [64, 128, 255], 1)
        # 64 / 255 * 2 = 0.502 -> 0.251 -> 64 ; the same samples as the device values
        self.assertEqual(pixels(pil), [(64, 128, 255)])

    def test_explicit_decode_beyond_the_range_is_limited(self):
        # Range [0 2], Decode [0 4]: sample 128 is 2.008 -> limited to 2 -> 1 -> 255; sample 64 is 1.004 -> 0.502 -> 128
        pil = self.convert(b"/N 3 /Range [0 2 0 2 0 2]", [128, 64, 0], 1, b"/Decode [0 4 0 4 0 4]")
        self.assertEqual(pixels(pil), [(255, 128, 0)])

    def test_cmyk_range(self):
        # Range [0 2] x4, default Decode: C=M=Y=0, K = 2 * 255 / 255 -> 1 -> black
        pil = self.convert(b"/N 4 /Range [0 2 0 2 0 2 0 2]", [0, 0, 0, 255], 1)
        self.assertEqual(pixels(pil.convert("RGB")), [(0, 0, 0)])

    def test_default_or_invalid_range_keeps_the_device_path(self):
        for profile in (b"/N 3 /Range [0 1 0 1 0 1]", b"/N 3 /Range [0 1]", b"/N 3 /Range [1 0 0 1 0 1]",
                        b"/N 3 /Range [0 (x) 0 1 0 1]"):
            with self.subTest(profile=profile):
                self.assertEqual(pixels(self.convert(profile, [1, 2, 3], 1)), [(1, 2, 3)])
        self.assertIsInstance(resolve_colorspace(["ICCBased", Stream(
            {'N': 3, 'Range': [0, 1, 0, 1, 0, 1], 'Length': 0}, b"")]), DeviceSpace)

    def test_range_of_a_device_alternate(self):
        # the alternate says DeviceRGB; the Range still limits
        pil = self.convert(b"/N 3 /Alternate /DeviceRGB /Range [0 2 0 2 0 2]", [128, 64, 0], 1,
                           b"/Decode [0 4 0 4 0 4]")
        self.assertEqual(pixels(pil), [(255, 128, 0)])
