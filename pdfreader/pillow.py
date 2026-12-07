import logging
import math
log = logging.getLogger(__name__)

from decimal import Decimal
from io import BytesIO
from itertools import chain

from bitarray import bitarray
from PIL import Image, ImageChops

from .colorspaces import (
    DeviceSpace, IndexedSpace, resolve_colorspace, convert_to_rgb, decoded_bytes_table, to_number,
)
from .exceptions import ImageConversionError
from .filters import limits
from .types.native import Array, apply_filter_multi

# Colour space abbreviations of inline images (ISO 32000-1, 8.9.7, table 93)
INLINE_COLORSPACES = {
    'G': 'DeviceGray',
    'RGB': 'DeviceRGB',
    'CMYK': 'DeviceCMYK',
    'I': 'Indexed',
}
# Names and inline image abbreviations of the image filters handled by to_Pillow
DCT_JPX_FILTERS = ('DCTDecode', 'DCT', 'JPXDecode')
CCITT_FILTERS = ('CCITTFaxDecode', 'CCF')
# Filters that return the encoded data unchanged (no decoder is implemented)
PASSTHROUGH_FILTERS = ('JBIG2Decode',)
GRAY_INVERT_TABLE = tuple(range(255, -1, -1))
# Missing image data is padded with zeros (broken images are still converted),
# but only up to this many bytes or to the size of the data that is present,
# whichever is larger. A declared size that needs more padding is rejected
# before anything proportional to it is allocated.
MAX_PADDING = 1 << 20
# Bits per component of the samples that can be unpacked to bytes
_SAMPLE_BITS = (1, 2, 4, 8, 16)
_INVERT_BYTES = bytes(range(255, -1, -1))
# Pillow stores image sizes in C integers
_MAX_DIMENSION = (1 << 31) - 1
# pixels times distinct alpha levels up to which the /Matte colour is removed
_MAX_UNMATTE_WORK = 1 << 30


def _as_int(value):
    """ An integer for an integer or an integral real number (2.0), else None """
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, (Decimal, float)):
        try:
            number = int(value)
        except (ValueError, OverflowError):
            return None
        return number if number == value else None
    return None


class PILImageMixin(object):

    @property
    def decoded(self):
        # Used for masks and CCITT images (1 bit); /BitsPerComponent is optional for image masks
        bpc = self.BitsPerComponent or 1
        data = bytes(self.filtered)
        if type(bpc) is int and bpc in (1, 2, 4, 8):
            # all the samples of a byte at once
            per_byte = 8 // bpc
            table = [tuple((value >> (8 - bpc * (i + 1))) & ((1 << bpc) - 1) for i in range(per_byte))
                     for value in range(256)]
            values = list(chain.from_iterable(map(table.__getitem__, data)))
        else:
            stream = bitarray()
            stream.frombytes(data)
            values = []
            for i in range(0, len(stream), bpc):
                component = stream[i:i + bpc]
                component.reverse()
                component.fill()
                component.reverse()
                values.append(int.from_bytes(component.tobytes(), 'big'))
        # Decode attr is optional
        decode = self.Decode
        return [decode[index] for index in values] if decode else values

    @staticmethod
    def get_pil_colorspace(pdf_cs):
        if isinstance(pdf_cs, Array) and pdf_cs and pdf_cs[0] == "ICCBased":
            # We don't support ICCBased color spaces that's why we use number of color components
            # to determine the alternate one
            icc_profile = pdf_cs[1]
            if icc_profile.N == 1:
                pdf_cs = "DeviceGray"
            elif icc_profile.N == 3:
                pdf_cs = "DeviceRGB"
            elif icc_profile.N == 4:
                pdf_cs = "DeviceCMYK"
            else:
                raise ImageConversionError(
                    "Unexpected number of color components {}".format(icc_profile.N)
                )
        elif isinstance(pdf_cs, Array) and pdf_cs and isinstance(pdf_cs[0], str):
            # [/CalRGB << ... >>], [/CalGray ...]: the name tells the mode
            pdf_cs = pdf_cs[0]

        if pdf_cs in ('DeviceRGB', 'RGB', 'CalRGB'):
            mode = "RGB"
        elif pdf_cs in ('DeviceCMYK', 'CMYK', 'CalCMYK'):
            mode = "CMYK"
        elif pdf_cs in ('DeviceGray', 'DeviceGrey', 'G', 'CalGray', 'CalGrey'):
            mode = "L"
        else:
            mode = "P"
        return mode

    @staticmethod
    def _expand_colorspace_name(name):
        return INLINE_COLORSPACES.get(name, name) if isinstance(name, str) else name

    def _expanded_colorspace(self):
        """ Colour space with inline image abbreviations (I, RGB, G, CMYK) expanded """
        cs = self.ColorSpace
        if isinstance(cs, Array) and cs:
            cs = Array(cs)
            cs[0] = self._expand_colorspace_name(cs[0])
            if cs[0] == 'Indexed' and len(cs) > 1:
                cs[1] = self._expand_colorspace_name(cs[1])
            return cs
        return self._expand_colorspace_name(cs)

    def _jpeg_data(self, filters):
        """ Content of the JPEG/JPEG 2000 file: the stream with all filters but the last one applied """
        raw = self.stream if hasattr(self, "stream") else self.data
        if len(filters) > 1:
            params = self.DecodeParms
            if isinstance(params, Array):
                params = params[:len(filters) - 1]
            raw = apply_filter_multi(Array(filters[:-1]), raw, params)
        return raw

    def _is_passthrough(self):
        """ True when the data length says nothing about the bitmap size: the last filter does
            not decode the data (JBIG2Decode returns the encoded bytes) and the image can be
            bilevel, which is all JBIG2 produces (ISO 32000-1, 7.4.7). An RGB/CMYK or
            multi-bit image cannot be JBIG2 data, so it is checked like any other. """
        filters = self.Filter
        if isinstance(filters, Array):
            filters = filters[-1] if filters else None
        if filters not in PASSTHROUGH_FILTERS:
            return False
        if self.ImageMask:
            return True
        if self.BitsPerComponent not in (None, 1):
            return False
        return self.get_pil_colorspace(self._expanded_colorspace()) in ("L", "P")

    def _check_declared_size(self, size, expected_size, available):
        """ Rejects a declared image size that the decoded data cannot back, before anything
            proportional to the declared size is allocated.

            expected_size is the number of bytes the declared Width, Height, components and bit
            depth need, available is the number of bytes decoded from the stream.

            Shortage up to max(MAX_PADDING, available) is tolerated and padded with zeros by the
            callers, so an image whose data backs the declared size is never rejected for being
            large. For passthrough filters the data length is meaningless; only the Pillow pixel
            limit protects memory there. """
        width, height = size
        if width < 0 or height < 0:
            raise ImageConversionError(
                "Invalid image size {}x{}; recovery_action: skip the image".format(width, height)
            )
        limit = Image.MAX_IMAGE_PIXELS
        if self._is_passthrough():
            if limit is not None and width * height > 2 * limit:
                raise ImageConversionError(
                    "Declared image size {}x{} ({} pixels) exceeds the Pillow limit of {} pixels "
                    "and the data is not decoded; recovery_action: skip the image or raise "
                    "PIL.Image.MAX_IMAGE_PIXELS".format(width, height, width * height, 2 * limit)
                )
            return
        if expected_size - available > max(MAX_PADDING, available):
            raise ImageConversionError(
                "Declared image size {}x{} needs {} bytes but only {} bytes are available; "
                "recovery_action: skip the image".format(width, height, expected_size, available)
            )

    def _check_pixel_buffer(self, size, bytes_per_pixel=1):
        """ Rejects an image whose pixel buffer would be larger than limits.MAX_DECODED_SIZE.

            Samples of 1, 2 or 4 bits are expanded to one byte each, so a small, or highly
            compressed, stream can describe a bitmap that is many times larger than its data.
            Unlike the Pillow pixel limit this does not look at how much data backs the image. """
        width, height = size
        limit = limits.MAX_DECODED_SIZE
        if limit is None:
            return
        if self._is_passthrough():
            # the stream holds encoded data, the Pillow pixel limit applies (_check_declared_size)
            return
        if width * height * bytes_per_pixel > limit:
            raise ImageConversionError(
                "Image size {}x{} needs {} bytes of pixel data, more than the limit of {} bytes; "
                "recovery_action: skip the image or raise "
                "pdfreader.filters.limits.MAX_DECODED_SIZE".format(
                    width, height, width * height * bytes_per_pixel, limit)
            )

    def _samples_8bit(self, size, bits, scale, components=1):
        """ Decoded samples as one byte per sample, the components of a pixel next to each other.

            Samples of 1, 2 and 4 bits are packed in a row, every row is padded to a whole byte.
            With scale they are stretched to the 0..255 range, otherwise they are kept as is (indexes).
            Of 16 bit samples the most significant byte is used.
            Broken data is truncated or padded with zeros like it is for 8 bit images. """
        width, height = size
        samples_in_row = width * components
        row_bytes = (samples_in_row * bits + 7) // 8
        expected_size = row_bytes * height
        self._check_declared_size(size, expected_size, len(self.filtered))
        self._check_pixel_buffer(size, components)
        raw = bytes(self.filtered)[:expected_size]
        raw += bytes(expected_size - len(raw))
        if bits == 8:
            return raw
        if bits == 16:
            return raw[::2]
        per_byte = 8 // bits
        mask = (1 << bits) - 1
        factor = 255 // mask if scale else 1
        table = [bytes(((value >> (8 - bits * (i + 1))) & mask) * factor for i in range(per_byte))
                 for value in range(256)]
        samples = b"".join(map(table.__getitem__, raw))
        padded_row = row_bytes * per_byte
        # the padding bits at the end of every row are dropped
        return b"".join(samples[start:start + samples_in_row] for start in range(0, len(samples), padded_row))

    def _image_size(self):
        """ Width and Height as integers (2.0 is accepted), ImageConversionError if they are not """
        size = []
        for name, value in (("Width", self.Width), ("Height", self.Height)):
            number = _as_int(value)
            if number is None:
                raise ImageConversionError(
                    "The image {} is missing or is not an integer: {!r}; "
                    "recovery_action: skip the image".format(name, value)
                )
            if number <= 0 or number > _MAX_DIMENSION:
                raise ImageConversionError(
                    "The image {} {} is not between 1 and {}; "
                    "recovery_action: skip the image".format(name, number, _MAX_DIMENSION)
                )
            size.append(number)
        return tuple(size)

    def _bits_per_component(self):
        bits = _as_int(self.BitsPerComponent or 8)
        if bits not in _SAMPLE_BITS:
            raise ImageConversionError(
                "Unsupported BitsPerComponent {!r}; recovery_action: use image.filtered and decode "
                "the image data yourself".format(self.BitsPerComponent)
            )
        return bits

    def _ccitt_columns(self, filters):
        """ /Columns of the CCITT filter (1728 by default), None for an image without one """
        if not filters or filters[-1] not in CCITT_FILTERS:
            return None
        params = self.DecodeParms
        if isinstance(params, Array):
            params = params[len(filters) - 1] if len(filters) <= len(params) else None
        columns = params.get('Columns', 1728) if hasattr(params, 'get') else 1728
        number = _as_int(columns)
        if number is None or number <= 0:
            raise ImageConversionError(
                "The CCITTFaxDecode Columns entry is not a positive integer: {!r}; "
                "recovery_action: skip the image".format(columns)
            )
        return number

    def _bilevel_data(self, size, columns=None):
        """ Data of a CCITT or mask image: one bit per pixel, rows padded to a whole byte.
            Short data is padded with zeros like it is for the other images, but the data of a
            passthrough filter (JBIG2Decode) says nothing about the bitmap and cannot be padded.

            CCITT rows are Columns pixels wide. When Columns exceeds the Width the rows are cut to
            the Width; a row narrower than the image has no defined content for the rest and is
            an error. """
        width, height = size
        if columns is not None and columns < width:
            raise ImageConversionError(
                "The CCITTFaxDecode Columns {} is smaller than the image Width {}; the rest of "
                "every row is undefined; recovery_action: skip the image".format(columns, width)
            )
        source_row = ((columns if columns is not None else width) + 7) // 8
        row_bytes = (width + 7) // 8
        expected_size = source_row * height
        data = bytes(self.filtered)
        self._check_declared_size(size, expected_size, len(data))
        self._check_pixel_buffer(size)
        if len(data) < expected_size and self._is_passthrough():
            raise ImageConversionError(
                "The image data of {} bytes is shorter than the {} bytes of the {}x{} bitmap and "
                "is not decoded; recovery_action: skip the image".format(
                    len(data), expected_size, size[0], size[1])
            )
        data = data[:expected_size]
        data += bytes(expected_size - len(data))
        if source_row != row_bytes:
            data = b"".join(data[start:start + row_bytes] for start in range(0, expected_size, source_row))
        return data.translate(_INVERT_BYTES) if self._has_inverted_decode() else data

    def _has_inverted_decode(self):
        decode = self.Decode
        return isinstance(decode, Array) and len(decode) == 2 and decode[0] == 1 and decode[1] == 0

    def to_Pillow(self, resources=None, apply_mask=False):
        """ Converts image into PIL.Image object.

            :param resources: page resources (a dictionary or an object with a ``ColorSpace`` entry
                such as ``viewer.resources``) that name the colour spaces of an inline image;
                only needed for an image whose colour space is a resource name; an inline image
                found by a viewer (``canvas.inline_images``) uses the resources of the page or
                form that drew it when this is omitted
            :param apply_mask: when true and the image has a soft mask (``/SMask``), an explicit
                stencil mask (``/Mask`` stream) or a colour-key mask (``/Mask`` array), the result
                is an ``RGBA`` image whose alpha channel holds the mask. Without a usable mask the
                image is returned exactly as when the parameter is false. The default (false)
                never changes the mode of the result.
            :return:  PIL.Image instance
            :raises ImageConversionError: if the image cannot be converted, for example when its
                declared size is far larger than the data of the stream, exceeds the Pillow
                decompression bomb limit or uses a colour space or a function that is not supported
        """
        if resources is None:
            resources = getattr(self, 'resources', None)
        try:
            img = self._to_pillow(resources)
            return self._apply_masks(img, resources) if apply_mask else img
        except OverflowError as error:
            raise ImageConversionError(
                "Image is too large to convert: {}; recovery_action: skip the image".format(error)
            ) from error
        except Image.DecompressionBombError as error:
            raise ImageConversionError(
                "Image is too large for Pillow: {}; recovery_action: skip the image or raise "
                "PIL.Image.MAX_IMAGE_PIXELS".format(error)
            ) from error

    def _apply_masks(self, img, resources):
        """ ``img`` with the alpha channel of its /SMask, /Mask stream or /Mask array, or ``img``
            itself when the image has none that can be used. /SMask wins over /Mask (ISO 32000-1,
            11.6.5.3). Masks are ignored for stencil images. """
        if getattr(self, 'ImageMask', None):
            return img
        img = self._jpx_alpha(img)
        smask = getattr(self, 'SMask', None)
        if isinstance(smask, PILImageMixin):
            return self._soft_masked(img, smask, resources)
        mask = getattr(self, 'Mask', None)
        if isinstance(mask, PILImageMixin):
            if not mask.ImageMask:
                return img
            return self._with_alpha(img, self._stencil_alpha(mask, img.size))
        if isinstance(mask, (list, tuple)):
            alpha = self._colour_key_alpha(mask, img.size, resources)
            return img if alpha is None else self._with_alpha(img, alpha)
        return img

    def _jpx_alpha(self, img):
        """ ``img`` of a JPXDecode image with the alpha channel of the JPEG 2000 data dropped unless
            /SMaskInData asks for it (ISO 32000-1, 8.9.5 table 89): 0 or absent means the opacity
            channel is ignored, 1 (a soft mask) and 2 (colours pre-blended with an unknown
            background, which cannot be undone) keep it as the alpha of the result. """
        if img.mode not in ('LA', 'RGBA') or self._last_filter() != 'JPXDecode':
            return img
        if _as_int(getattr(self, 'SMaskInData', None)) in (1, 2):
            return img
        mode, bytes_per_pixel = ('L', 1) if img.mode == 'LA' else ('RGB', 3)
        self._check_pixel_buffer(img.size, bytes_per_pixel)
        return img.convert(mode)

    def _last_filter(self):
        filters = self.Filter
        if isinstance(filters, Array):
            filters = filters[-1] if filters else None
        return filters

    @staticmethod
    def _resample(alpha, size, method):
        if alpha.size == size:
            return alpha
        return alpha.resize(size, method)

    def _with_alpha(self, img, alpha):
        """ RGBA image of ``img`` with ``alpha`` (mode L, the size of the image) as its alpha channel """
        self._check_pixel_buffer(img.size, 4)
        rgba = img.convert('RGBA')
        if img.mode in ('RGBA', 'LA', 'PA'):
            alpha = ImageChops.multiply(rgba.getchannel('A'), alpha)
        rgba.putalpha(alpha)
        return rgba

    def _soft_masked(self, img, smask, resources):
        mask_img = smask.to_Pillow()
        mask_size = mask_img.size
        method = getattr(Image, 'Resampling', Image).BILINEAR
        alpha = self._resample(mask_img.convert('L'), img.size, method)
        matte = self._matte_rgb(smask, resources) if mask_size == img.size else None
        if matte is not None:
            return self._with_alpha(self._unmatte(img, alpha, matte), alpha)
        return self._with_alpha(img, alpha)

    def _matte_rgb(self, smask, resources):
        """ RGB colour of the soft mask /Matte entry, None when it is absent or unusable """
        matte = smask.Matte
        if not isinstance(matte, (list, tuple)) or not matte:
            return None
        try:
            space = self._colorspace(resources)
            if isinstance(space, IndexedSpace) or len(matte) != space.n:
                return None
            return tuple(space.to_rgb([to_number(value, "The Matte entry") for value in matte]))
        except (ImageConversionError, ValueError, TypeError, ArithmeticError):
            return None

    @staticmethod
    def _unmatte(img, alpha, matte):
        """ Undoes the pre-blending of the colour with the matte colour: c = m + (c' - m) / alpha
            (ISO 32000-1, 11.6.5.3). Pixels are handled by alpha value, with lookup tables. """
        levels = [value for _, value in alpha.getcolors(256) or () if value not in (0, 255)]
        if len(levels) * img.size[0] * img.size[1] > _MAX_UNMATTE_WORK:
            # one pass over the image per alpha level: too slow, keep the stored colours
            return img
        rgb = img.convert('RGB')
        bands = rgb.split()
        result = [band.copy() for band in bands]
        for value in levels:
            selected = alpha.point([255 if i == value else 0 for i in range(256)])
            for index, band in enumerate(bands):
                m = matte[index]
                table = [min(255, max(0, int(math.floor(m + (v - m) * 255.0 / value + 0.5))))
                         for v in range(256)]
                result[index].paste(band.point(table), mask=selected)
        return Image.merge('RGB', result)

    @staticmethod
    def _stencil_alpha(mask, size):
        """ Alpha of an explicit /Mask stream: a sample of 1 (after /Decode) masks the pixel out """
        stencil = mask.to_Pillow().convert('L').point([255] + [0] * 255)
        return PILImageMixin._resample(stencil, size, Image.NEAREST)

    def _colour_key_alpha(self, ranges, size, resources):
        """ Alpha (mode L) of a colour-key /Mask array, or None when it does not apply: the pixels
            whose samples all lie within the ranges are transparent. The ranges are compared with
            the stored samples, before /Decode. """
        filters = self._last_filter()
        if filters in DCT_JPX_FILTERS or filters in CCITT_FILTERS or filters in PASSTHROUGH_FILTERS:
            return None
        space = self._colorspace(resources)
        bits = self._bits_per_component()
        numbers = [_as_int(value) for value in ranges]
        if len(numbers) != 2 * space.n or None in numbers or self._image_size() != size:
            return None
        if bits == 16:
            return self._colour_key_alpha_16(numbers, size, space.n)
        samples = self._samples_8bit(size, bits, False, space.n)
        alpha = None
        for component in range(space.n):
            low, high = numbers[2 * component], numbers[2 * component + 1]
            table = bytes(0 if low <= v <= high else 255 for v in range(256))
            opaque = Image.frombytes('L', size, samples[component::space.n].translate(table))
            alpha = opaque if alpha is None else ImageChops.lighter(alpha, opaque)
        return alpha

    def _colour_key_alpha_16(self, numbers, size, components):
        """ Alpha of a colour-key mask of a 16 bit image: the ranges are compared with the whole
            16 bit samples (0..65535). Every sample is split into its high and low byte, a
            range is then two lookups per byte, with no per-pixel Python work. """
        width, height = size
        expected_size = width * components * 2 * height
        self._check_declared_size(size, expected_size, len(self.filtered))
        self._check_pixel_buffer(size, components * 2)
        raw = bytes(self.filtered)[:expected_size]
        raw += bytes(expected_size - len(raw))
        transparent = None
        for component in range(components):
            high_bytes = Image.frombytes('L', size, raw[2 * component::2 * components])
            low_bytes = Image.frombytes('L', size, raw[2 * component + 1::2 * components])
            inside = self._within_16(high_bytes, low_bytes, numbers[2 * component], numbers[2 * component + 1])
            transparent = inside if transparent is None else ImageChops.multiply(transparent, inside)
        return ImageChops.invert(transparent)

    @staticmethod
    def _within_16(high_bytes, low_bytes, low, high):
        """ Mode L image, 255 where low <= sample <= high for the 16 bit sample whose high and
            low bytes are given, else 0 """
        low, high = max(low, 0), min(high, 0xFFFF)
        if low > high:
            return Image.new('L', high_bytes.size, 0)
        low_hi, low_lo = divmod(low, 256)
        high_hi, high_lo = divmod(high, 256)

        def table(test):
            return [255 if test(i) else 0 for i in range(256)]

        if low_hi == high_hi:
            return ImageChops.multiply(high_bytes.point(table(lambda i: i == low_hi)),
                                       low_bytes.point(table(lambda i: low_lo <= i <= high_lo)))
        inside = high_bytes.point(table(lambda i: low_hi < i < high_hi))
        at_low = ImageChops.multiply(high_bytes.point(table(lambda i: i == low_hi)),
                                     low_bytes.point(table(lambda i: i >= low_lo)))
        at_high = ImageChops.multiply(high_bytes.point(table(lambda i: i == high_hi)),
                                      low_bytes.point(table(lambda i: i <= high_lo)))
        return ImageChops.lighter(inside, ImageChops.lighter(at_low, at_high))

    @staticmethod
    def _named_colorspaces(resources):
        """ Function from a name to the colour space of the resource dictionary """
        if resources is None:
            return None

        def named(name):
            spaces = resources.get('ColorSpace') if hasattr(resources, 'get') else getattr(
                resources, 'ColorSpace', None)
            return spaces.get(name) if hasattr(spaces, 'get') else None
        return named

    def _colorspace(self, resources):
        return resolve_colorspace(self.ColorSpace, self._named_colorspaces(resources))

    def _decode_pairs(self, components):
        """ /Decode as (min, max) pairs, None when it is absent """
        decode = self.Decode
        if decode is None or (isinstance(decode, (list, tuple)) and not decode):
            return None
        if not isinstance(decode, (list, tuple)) or len(decode) != 2 * components:
            raise ImageConversionError(
                "The image Decode array does not have {} entries; recovery_action: skip the "
                "image".format(2 * components)
            )
        numbers = [to_number(value, "The image Decode entry") for value in decode]
        return list(zip(numbers[::2], numbers[1::2]))

    @staticmethod
    def _decode_device_image(img, pairs, components, jpeg=False):
        """ Applies Decode to the bands of a gray, RGB or CMYK image: every sample of the
            component is mapped to Dmin + sample * (Dmax - Dmin) / 255 (ISO 32000-1, 8.9.5.2).

            Pillow reads a CMYK JPEG as ink values, the stored samples inverted. That is what
            Decode [1 0 1 0 1 0 1 0] of an Adobe CMYK JPEG asks for, so it and the default
            array leave the image as it is, any other array is applied to the stored samples. """
        if pairs is None or pairs == [(0.0, 1.0)] * components:
            return img
        tables = decoded_bytes_table(pairs)
        if jpeg and components == 4:
            if pairs == [(1.0, 0.0)] * 4:
                return img
            tables = [table[::-1] for table in tables]
        return img.point([value for table in tables for value in table])

    def _to_pillow(self, resources=None):
        filters = self.Filter
        if not isinstance(filters, Array):
            filters = [filters] if filters else []
        filter = filters[-1] if filters else None

        if filter in DCT_JPX_FILTERS:
            img = Image.open(BytesIO(self._jpeg_data(filters)))
            return img if filter not in ('DCTDecode', 'DCT') else self._decode_jpeg(img, resources)

        size = self._image_size()
        if filter in CCITT_FILTERS or self.ImageMask:
            return Image.frombytes("1", size, self._bilevel_data(size, self._ccitt_columns(filters)))
        return self._raw_image(self._colorspace(resources), size)

    def _decode_jpeg(self, img, resources):
        """ Decode array and colour space of a JPEG image; without them Pillow's image is returned """
        bands = {'L': 1, 'RGB': 3, 'CMYK': 4}.get(img.mode)
        if bands is None:
            return img
        try:
            space = self._colorspace(resources)
        except ImageConversionError:
            space = None  # the JPEG data say what the image is
        if space is not None and not isinstance(space, DeviceSpace):
            if space.n != bands:
                raise ImageConversionError(
                    "The JPEG image has {} components but its {} colour space {}; "
                    "recovery_action: skip the image".format(bands, space.name, space.n)
                )
            self._check_pixel_buffer(img.size, max(bands, 3))
            samples = img.tobytes()
            if img.mode == 'CMYK':
                samples = samples.translate(_INVERT_BYTES)  # the stored samples
            return self._from_samples(space, samples, img.size, 8, self._decode_pairs(bands))
        return self._decode_device_image(img, self._decode_pairs(bands), bands, jpeg=True)

    def _raw_image(self, space, size):
        if isinstance(space, DeviceSpace):
            cs = space.kind
            bpc = self._bits_per_component()
            if bpc != 8:
                img = Image.frombytes(cs, size, self._samples_8bit(size, bpc, True, space.n))
            else:
                raw = self._recover_broken_image_if_necessary(cs, size, bytes(self.filtered))
                img = Image.frombytes(cs, size, raw)
            return self._decode_device_image(img, self._decode_pairs(space.n), space.n)
        if isinstance(space, IndexedSpace):
            bits = self._indexed_bits()
            samples = self._samples_8bit(size, bits, False)
        elif space.n == 1:
            bits = min(self._bits_per_component(), 8)
            samples = self._samples_8bit(size, self._bits_per_component(), False)
        else:
            bits = 8
            self._check_pixel_buffer(size, 3)
            samples = self._samples_8bit(size, self._bits_per_component(), True, space.n)
        return self._from_samples(space, samples, size, bits, self._decode_pairs(space.n))

    def _from_samples(self, space, samples, size, bits, pairs):
        """ Image of 8 bit samples of an Indexed, Separation, DeviceN or Lab colour space.

            ``samples`` are the indexes (of ``bits`` bits) of a one component space, else the
            samples stretched to 0..255. One component images become palette images, the
            palette holds the RGB colour of every possible index; the others are converted
            once per distinct colour to an RGB image. """
        if space.n > 1:
            return Image.frombytes("RGB", size, convert_to_rgb(space, samples, pairs or space.default_decode(8)))
        maximum = (1 << bits) - 1
        low, high = pairs[0] if pairs else space.default_decode(bits)[0]
        img = Image.frombytes("P", size, samples)
        if isinstance(space, IndexedSpace):
            if (low, high) == (0.0, float(maximum)):
                palette = space.palette()
            else:
                palette = space.palette(maximum + 1, lambda i: int(math.floor(low + i * (high - low) / maximum + 0.5)))
        else:
            palette = b"".join(bytes(space.to_rgb([low + i * (high - low) / maximum])) for i in range(maximum + 1))
        img.putpalette(palette)
        return img

    def _indexed_bits(self):
        bits = self._bits_per_component()
        if bits == 16:
            raise ImageConversionError(
                "Unsupported BitsPerComponent 16 of an Indexed image; recovery_action: skip the image")
        return bits

    def _recover_broken_image_if_necessary(self, cs, size, raw):
        n_pixels = size[0] * size[1]
        n_components = {'RGB': 3, 'CMYK': 4}.get(cs, 1)
        self._check_declared_size(size, n_pixels * n_components, len(raw))
        self._check_pixel_buffer(size, n_components)
        if cs == 'RGB':
            expected_size = n_pixels * 3
        elif cs == 'CMYK':
            expected_size = n_pixels * 4
        elif cs == 'L' or cs == 'P':
            expected_size = n_pixels
        else:
            raise ImageConversionError(
                "Unsupported image mode: {}".format(cs),
                recovery_action="Use image.filtered and decode the image data yourself"
            )

        n_bytes = len(raw)
        # Try to work around broken images
        if n_bytes > expected_size:
            log.debug("Too many bytes fir the image. Truncating.")
            raw = raw[:expected_size]
        elif n_bytes < expected_size:
            log.debug("not enough bytes for the image. Appending zeros.")
            raw += bytes(expected_size - len(raw))

        return raw