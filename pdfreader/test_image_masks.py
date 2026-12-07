import unittest

from pdfreader.exceptions import ImageConversionError
from pdfreader.filters import limits
from pdfreader.test_pillow import RGB_JPEG, inline_images, xobject_image


def mask_object(dictionary, data):
    """ Image XObject (object 6) used as a mask of /Im0 """
    return (b"<< /Type /XObject /Subtype /Image " + dictionary + b" /Length " +
            str(len(data)).encode("ascii") + b" >>\nstream\n" + data + b"\nendstream")


RGB_2X2 = b"\xff\x00\x00" b"\x00\xff\x00" b"\x00\x00\xff" b"\xff\xff\xff"
IMAGE = b"/Width 2 /Height 2 /ColorSpace /DeviceRGB /BitsPerComponent 8 "
GRAY_MASK = b"/Width 2 /Height 2 /ColorSpace /DeviceGray /BitsPerComponent 8"


def masked(image_dict, image_data, mask_dict=None, mask_data=b"", entry=b"/SMask", apply_mask=True):
    extra = [mask_object(mask_dict, mask_data)] if mask_dict is not None else []
    reference = entry + b" 6 0 R" if extra else b""
    image = xobject_image(image_dict + b" " + reference, image_data, extra)
    return image.to_Pillow(apply_mask=apply_mask)


def pixels(img):
    data = img.tobytes()
    step = len(img.getbands())
    return [tuple(data[i:i + step]) for i in range(0, len(data), step)]


class TestSoftMask(unittest.TestCase):

    def test_alpha_from_gray_mask(self):
        img = masked(IMAGE, RGB_2X2, GRAY_MASK, b"\x00\x55\xaa\xff")
        self.assertEqual(img.mode, "RGBA")
        self.assertEqual(pixels(img), [(255, 0, 0, 0), (0, 255, 0, 85), (0, 0, 255, 170), (255, 255, 255, 255)])

    def test_default_keeps_mode_and_pixels(self):
        img = masked(IMAGE, RGB_2X2, GRAY_MASK, b"\x00\x55\xaa\xff", apply_mask=False)
        self.assertEqual(img.mode, "RGB")
        self.assertEqual(pixels(img)[0], (255, 0, 0))
        image = xobject_image(IMAGE + b" /SMask 6 0 R", RGB_2X2, [mask_object(GRAY_MASK, bytes(4))])
        self.assertEqual(image.to_Pillow().mode, "RGB")

    def test_gray_image_becomes_rgba(self):
        img = masked(b"/Width 2 /Height 1 /ColorSpace /DeviceGray /BitsPerComponent 8", b"\x10\x20",
                     b"/Width 2 /Height 1 /ColorSpace /DeviceGray /BitsPerComponent 8", b"\x80\xff")
        self.assertEqual(pixels(img), [(16, 16, 16, 128), (32, 32, 32, 255)])

    def test_mask_decode_and_other_bit_depths(self):
        img = masked(IMAGE, RGB_2X2, GRAY_MASK + b" /Decode [1 0]", b"\x00\x55\xaa\xff")
        self.assertEqual([p[3] for p in pixels(img)], [255, 170, 85, 0])
        # 4 bits per component: 0..15 stretched to 0..255, rows padded to a byte
        img = masked(IMAGE, RGB_2X2, b"/Width 2 /Height 2 /ColorSpace /DeviceGray /BitsPerComponent 4",
                     b"\x0f" b"\x78")
        self.assertEqual([p[3] for p in pixels(img)], [0, 255, 119, 136])
        # 1 bit per component
        img = masked(IMAGE, RGB_2X2, b"/Width 2 /Height 2 /ColorSpace /DeviceGray /BitsPerComponent 1",
                     b"\x40\x80")
        self.assertEqual([p[3] for p in pixels(img)], [0, 255, 255, 0])
        # 16 bits per component: the high byte
        img = masked(IMAGE, RGB_2X2, b"/Width 2 /Height 2 /ColorSpace /DeviceGray /BitsPerComponent 16",
                     b"\x00\x00\x40\x01\x80\x00\xff\xff")
        self.assertEqual([p[3] for p in pixels(img)], [0, 64, 128, 255])

    def test_mask_of_other_size_is_scaled(self):
        # same width, one row: every row of the image gets the same alpha
        img = masked(IMAGE, RGB_2X2, b"/Width 2 /Height 1 /ColorSpace /DeviceGray /BitsPerComponent 8",
                     b"\x00\xff")
        self.assertEqual([p[3] for p in pixels(img)], [0, 255, 0, 255])
        # a uniform larger mask stays uniform
        img = masked(IMAGE, RGB_2X2, b"/Width 4 /Height 4 /ColorSpace /DeviceGray /BitsPerComponent 8",
                     b"\xc8" * 16)
        self.assertEqual({p[3] for p in pixels(img)}, {200})
        self.assertEqual(img.size, (2, 2))
        img = masked(IMAGE, RGB_2X2, b"/Width 1 /Height 1 /ColorSpace /DeviceGray /BitsPerComponent 8", b"\x80")
        self.assertEqual({p[3] for p in pixels(img)}, {128})

    def test_matte_is_removed(self):
        # c = m + (c' - m) * 255 / alpha
        image = b"/Width 2 /Height 1 /ColorSpace /DeviceRGB /BitsPerComponent 8"
        mask = b"/Width 2 /Height 1 /ColorSpace /DeviceGray /BitsPerComponent 8 /Matte [1 1 1]"
        img = masked(image, b"\x9b\x9b\x9b" b"\x10\x20\x30", mask, b"\x80\x00")
        # 255 + (155 - 255) * 255 / 128 = 55.78 -> 56; alpha 0 keeps the stored colour
        self.assertEqual(pixels(img), [(56, 56, 56, 128), (16, 32, 48, 0)])
        img = masked(image, b"\x64\x32\x00" b"\x10\x20\x30", mask.replace(b"[1 1 1]", b"[0 0 0]"), b"\x80\xff")
        # 100 * 255 / 128 = 199.2, 50 * 255 / 128 = 99.6, a full alpha is not changed
        self.assertEqual(pixels(img), [(199, 100, 0, 128), (16, 32, 48, 255)])

    def test_matte_is_kept_when_too_costly(self):
        from unittest import mock
        image = b"/Width 1 /Height 1 /ColorSpace /DeviceRGB /BitsPerComponent 8"
        mask = image.replace(b"DeviceRGB", b"DeviceGray") + b" /Matte [0 0 0]"
        with mock.patch('pdfreader.pillow._MAX_UNMATTE_WORK', 0):
            img = masked(image, b"\x64\x32\x00", mask, b"\x80")
        self.assertEqual(pixels(img), [(100, 50, 0, 128)])

    def test_matte_ignored_when_unusable(self):
        base = b"/Width 1 /Height 1 /ColorSpace /DeviceRGB /BitsPerComponent 8"
        mask = b"/Width 1 /Height 1 /ColorSpace /DeviceGray /BitsPerComponent 8 /Matte "
        for matte in (b"[0 0]", b"[/a /b /c]", b"5", b"[]"):
            img = masked(base, b"\x64\x32\x00", mask + matte, b"\x80")
            self.assertEqual(pixels(img), [(100, 50, 0, 128)], matte)
        # a matte needs a mask of the size of the image
        img = masked(IMAGE, RGB_2X2, b"/Width 1 /Height 1 /ColorSpace /DeviceGray /BitsPerComponent 8 /Matte [0 0 0]",
                     b"\x80")
        self.assertEqual(pixels(img)[0], (255, 0, 0, 128))

    def test_jpeg_with_soft_mask(self):
        img = masked(b"/Width 2 /Height 2 /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /DCTDecode",
                     RGB_JPEG, GRAY_MASK, b"\x00\x55\xaa\xff")
        self.assertEqual(img.mode, "RGBA")
        self.assertEqual([p[3] for p in pixels(img)], [0, 85, 170, 255])

    def test_unusable_soft_masks_are_ignored(self):
        for entry in (b"/SMask 99 0 R", b"/SMask /None", b"/SMask 5", b"/SMask << /A 1 >>", b"/SMask [1 2]"):
            image = xobject_image(IMAGE + entry, RGB_2X2)
            self.assertEqual(image.to_Pillow(apply_mask=True).mode, "RGB", entry)

    def test_broken_soft_mask_raises(self):
        with self.assertRaises(ImageConversionError):
            masked(IMAGE, RGB_2X2, b"/Width 100000 /Height 100000 /ColorSpace /DeviceGray /BitsPerComponent 8",
                   b"\x00")
        with self.assertRaises(ImageConversionError):
            masked(IMAGE, RGB_2X2, b"/Width /x /Height 2 /ColorSpace /DeviceGray", b"\x00")
        # but the image alone is still converted
        self.assertEqual(masked(IMAGE, RGB_2X2, GRAY_MASK, b"\x00", apply_mask=False).mode, "RGB")

    def test_short_mask_data_is_padded(self):
        img = masked(IMAGE, RGB_2X2, GRAY_MASK, b"\xff\xff")
        self.assertEqual([p[3] for p in pixels(img)], [255, 255, 0, 0])

    def test_inline_and_stencil_images_have_no_soft_mask(self):
        image = inline_images(b"/W 2 /H 1 /CS /G /BPC 8", b"\x01\x02")[0]
        self.assertEqual(image.to_Pillow(apply_mask=True).mode, "L")
        stencil = xobject_image(b"/Width 2 /Height 2 /ImageMask true /SMask 6 0 R", b"\x40\x80",
                                [mask_object(GRAY_MASK, bytes(4))])
        self.assertEqual(stencil.to_Pillow(apply_mask=True).mode, "1")


class TestColourKeyMask(unittest.TestCase):

    def key(self, image_dict, data, ranges):
        return masked(image_dict + b" /Mask [" + ranges + b"]", data, entry=b"")

    def test_rgb(self):
        # white and the pure green pixel are transparent, the others are not
        img = self.key(IMAGE, RGB_2X2, b"250 255 250 255 250 255")
        self.assertEqual(pixels(img), [(255, 0, 0, 255), (0, 255, 0, 255), (0, 0, 255, 255), (255, 255, 255, 0)])
        img = self.key(IMAGE, RGB_2X2, b"0 0 255 255 0 0")
        self.assertEqual([p[3] for p in pixels(img)], [255, 0, 255, 255])

    def test_every_component_must_match(self):
        img = self.key(IMAGE, RGB_2X2, b"0 255 0 0 0 0")  # red any, green 0, blue 0: only the red pixel
        self.assertEqual([p[3] for p in pixels(img)], [0, 255, 255, 255])

    def test_gray_and_packed_samples(self):
        img = self.key(b"/Width 2 /Height 1 /ColorSpace /DeviceGray /BitsPerComponent 8", b"\x05\x80", b"0 10")
        self.assertEqual(pixels(img), [(5, 5, 5, 0), (128, 128, 128, 255)])
        # 1 bit: rows padded to a byte; sample 1 is transparent
        img = self.key(b"/Width 3 /Height 2 /ColorSpace /DeviceGray /BitsPerComponent 1", b"\xa0\x40", b"1 1")
        self.assertEqual([p[3] for p in pixels(img)], [0, 255, 0, 255, 0, 255])
        # 4 bits: the stored sample 0xA of the second pixel
        img = self.key(b"/Width 2 /Height 1 /ColorSpace /DeviceGray /BitsPerComponent 4", b"\x3a", b"10 10")
        self.assertEqual([p[3] for p in pixels(img)], [255, 0])

    def test_indexed_compares_indexes(self):
        img = self.key(b"/Width 3 /Height 1 /ColorSpace [/Indexed /DeviceRGB 2 <ff0000 00ff00 0000ff>] "
                       b"/BitsPerComponent 8", b"\x00\x01\x02", b"1 1")
        self.assertEqual(pixels(img), [(255, 0, 0, 255), (0, 255, 0, 0), (0, 0, 255, 255)])

    def test_ranges_apply_to_stored_samples_not_decoded_ones(self):
        img = self.key(b"/Width 2 /Height 1 /ColorSpace /DeviceGray /BitsPerComponent 8 /Decode [1 0]",
                       b"\x05\x80", b"0 10")
        self.assertEqual(pixels(img), [(250, 250, 250, 0), (127, 127, 127, 255)])

    def test_unusable_arrays_are_ignored(self):
        for ranges in (b"0 255", b"0 1 2", b"/a /b /c /d /e /f", b"1.5 2 0 255 0 255", b""):
            image = xobject_image(IMAGE + b" /Mask [" + ranges + b"]", RGB_2X2)
            self.assertEqual(image.to_Pillow(apply_mask=True).mode, "RGB", ranges)
        # JPEG data leaves the image alone
        image = xobject_image(b"/Width 2 /Height 2 /ColorSpace /DeviceRGB /BitsPerComponent 8 "
                              b"/Filter /DCTDecode /Mask [0 255 0 255 0 255]", RGB_JPEG)
        self.assertEqual(image.to_Pillow(apply_mask=True).mode, "RGB")

    def test_16_bit_samples_are_compared_whole(self):
        gray = b"/Width 6 /Height 1 /ColorSpace /DeviceGray /BitsPerComponent 16 "
        # 0x0000, 0x00ff, 0x0100, 0x01ff, 0x0200, 0xffff against [255 512]: the range crosses
        # the high byte boundary, the same low byte is inside or outside depending on the high one
        data = b"\x00\x00" b"\x00\xff" b"\x01\x00" b"\x01\xff" b"\x02\x00" b"\xff\xff"
        img = self.key(gray, data, b"255 512")
        self.assertEqual([p[3] for p in pixels(img)], [255, 0, 0, 0, 0, 255])
        img = self.key(gray, data, b"256 511")  # both ends have different high bytes, low bytes 0 and 255
        self.assertEqual([p[3] for p in pixels(img)], [255, 255, 0, 0, 255, 255])
        img = self.key(gray, data, b"1 255")  # one high byte
        self.assertEqual([p[3] for p in pixels(img)], [255, 0, 255, 255, 255, 255])
        img = self.key(gray, data, b"0 65535")
        self.assertEqual([p[3] for p in pixels(img)], [0] * 6)
        img = self.key(gray, data, b"65535 65535")
        self.assertEqual([p[3] for p in pixels(img)], [255] * 5 + [0])
        # an empty range (min > max) or one above the 16 bit values matches nothing
        for ranges in (b"10 5", b"70000 80000"):
            self.assertEqual([p[3] for p in pixels(self.key(gray, data, ranges))], [255] * 6)
        # the high byte alone would match [0 0], the whole sample does not
        img = self.key(gray, data, b"0 0")
        self.assertEqual([p[3] for p in pixels(img)], [0, 255, 255, 255, 255, 255])

    def test_16_bit_components_must_all_match(self):
        rgb = b"/Width 3 /Height 1 /ColorSpace /DeviceRGB /BitsPerComponent 16 "
        data = (b"\x01\x00\x02\x00\x03\x00" b"\x01\x00\x02\x01\x03\x00" b"\x00\x01\x02\x00\x03\x00")
        img = self.key(rgb, data, b"256 256 512 512 768 768")
        self.assertEqual([p[3] for p in pixels(img)], [0, 255, 255])
        # the displayed colour is the high bytes of the samples, as without a mask
        self.assertEqual(pixels(img)[1][:3], (1, 2, 3))

    def test_16_bit_short_data_is_padded(self):
        img = self.key(b"/Width 2 /Height 1 /ColorSpace /DeviceGray /BitsPerComponent 16 ", b"\x00\x05", b"0 0")
        self.assertEqual([p[3] for p in pixels(img)], [255, 0])

    def test_default_is_not_masked(self):
        image = xobject_image(IMAGE + b" /Mask [250 255 250 255 250 255]", RGB_2X2)
        self.assertEqual(image.to_Pillow().mode, "RGB")

    def test_soft_mask_wins(self):
        img = masked(IMAGE + b" /Mask [250 255 250 255 250 255]", RGB_2X2, GRAY_MASK, b"\x01\x02\x03\x04")
        self.assertEqual([p[3] for p in pixels(img)], [1, 2, 3, 4])

    def test_too_large_pixel_buffer_is_rejected(self):
        old = limits.MAX_DECODED_SIZE
        limits.MAX_DECODED_SIZE = 5
        try:
            with self.assertRaises(ImageConversionError):
                self.key(b"/Width 2 /Height 1 /ColorSpace /DeviceGray /BitsPerComponent 8", b"\x05\x80", b"0 10")
        finally:
            limits.MAX_DECODED_SIZE = old


class TestStencilMask(unittest.TestCase):
    MASK = b"/Width 2 /Height 2 /ImageMask true /BitsPerComponent 1"

    def test_sample_one_is_masked_out(self):
        img = masked(IMAGE, RGB_2X2, self.MASK, b"\x40\x80", entry=b"/Mask")
        self.assertEqual(img.mode, "RGBA")
        self.assertEqual([p[3] for p in pixels(img)], [255, 0, 0, 255])

    def test_decode_inverts_the_mask(self):
        img = masked(IMAGE, RGB_2X2, self.MASK + b" /Decode [1 0]", b"\x40\x80", entry=b"/Mask")
        self.assertEqual([p[3] for p in pixels(img)], [0, 255, 255, 0])

    def test_mask_of_other_size_is_scaled(self):
        # 4x4 mask made of four 2x2 blocks: the top left one is masked out
        rows = b"\xc0\xc0\x00\x00"
        img = masked(IMAGE, RGB_2X2, b"/Width 4 /Height 4 /ImageMask true /BitsPerComponent 1", rows, entry=b"/Mask")
        self.assertEqual([p[3] for p in pixels(img)], [0, 255, 255, 255])

    def test_mask_that_is_not_a_stencil_is_ignored(self):
        img = masked(IMAGE, RGB_2X2, GRAY_MASK, bytes(4), entry=b"/Mask")
        self.assertEqual(img.mode, "RGB")

    def test_default_is_not_masked(self):
        img = masked(IMAGE, RGB_2X2, self.MASK, b"\x40\x80", entry=b"/Mask", apply_mask=False)
        self.assertEqual(img.mode, "RGB")


if __name__ == "__main__":
    unittest.main()


def jpx_available():
    try:
        from PIL import features
        return bool(features.check('jpg_2000'))
    except Exception:
        return False


def jpx_data(mode, pixel):
    """ Lossless JPEG 2000 file of 2x2 pixels of one colour, made by Pillow's own encoder """
    from io import BytesIO
    from PIL import Image
    binary = BytesIO()
    Image.new(mode, (2, 2), pixel).save(binary, format="JPEG2000", irreversible=False)
    return binary.getvalue()


def skip_without_encoder(test):
    # some builds read JPEG 2000 but cannot write it
    def wrapper(self):
        try:
            jpx_data("RGBA", (0, 0, 0, 0))
        except (OSError, KeyError, ValueError):
            self.skipTest("Pillow cannot write JPEG 2000")
        return test(self)
    wrapper.__name__ = test.__name__
    return wrapper


@unittest.skipUnless(jpx_available(), "Pillow without JPEG 2000 support")
class TestJPXAlpha(unittest.TestCase):
    JPX = b"/Width 2 /Height 2 /Filter /JPXDecode "

    def image(self, entries, mode="RGBA", pixel=(10, 20, 30, 128), extra=()):
        return xobject_image(self.JPX + entries, jpx_data(mode, pixel), extra)

    @skip_without_encoder
    def test_alpha_is_ignored_without_smaskindata(self):
        # ISO 32000-1, table 89: 0 is the default, the opacity channel is ignored
        for entries in (b"", b"/SMaskInData 0"):
            image = self.image(entries)
            self.assertEqual(image.to_Pillow().mode, "RGBA", entries)  # the default converter is unchanged
            img = image.to_Pillow(apply_mask=True)
            self.assertEqual(img.mode, "RGB", entries)
            self.assertEqual(pixels(img)[0], (10, 20, 30))
        img = self.image(b"", "LA", (50, 200)).to_Pillow(apply_mask=True)
        self.assertEqual((img.mode, pixels(img)[0]), ("L", (50,)))

    @skip_without_encoder
    def test_alpha_is_used_for_smaskindata_1_and_2(self):
        for value in (b"1", b"2"):
            img = self.image(b"/SMaskInData " + value).to_Pillow(apply_mask=True)
            self.assertEqual((img.mode, pixels(img)[3]), ("RGBA", (10, 20, 30, 128)))
        img = self.image(b"/SMaskInData 1", "LA", (50, 200)).to_Pillow(apply_mask=True)
        self.assertEqual((img.mode, pixels(img)[0]), ("LA", (50, 200)))

    @skip_without_encoder
    def test_image_without_alpha_is_unchanged(self):
        for value in (b"", b"/SMaskInData 1"):
            img = self.image(value, "RGB", (1, 2, 3)).to_Pillow(apply_mask=True)
            self.assertEqual((img.mode, pixels(img)[0]), ("RGB", (1, 2, 3)))

    @skip_without_encoder
    def test_smask_is_multiplied_with_the_codestream_alpha_when_both_are_asked_for(self):
        mask = mask_object(GRAY_MASK, b"\x80\x80\x80\x80")
        img = self.image(b"/SMaskInData 1 /SMask 6 0 R", extra=[mask]).to_Pillow(apply_mask=True)
        self.assertEqual(pixels(img)[0], (10, 20, 30, 64))
        # without SMaskInData the codestream alpha is dropped, only the SMask counts
        img = self.image(b"/SMask 6 0 R", extra=[mask]).to_Pillow(apply_mask=True)
        self.assertEqual(pixels(img)[0], (10, 20, 30, 128))

    @skip_without_encoder
    def test_decode_array_is_ignored(self):
        # ISO 32000-1, table 89: Decode is ignored for JPXDecode when ImageMask is false
        for apply_mask in (False, True):
            img = self.image(b"/ColorSpace /DeviceRGB /Decode [1 0 1 0 1 0]", "RGB", (1, 2, 3)).to_Pillow(
                apply_mask=apply_mask)
            self.assertEqual(pixels(img)[0], (1, 2, 3))
