import logging
log = logging.getLogger(__name__)

from decimal import Decimal
from io import BytesIO
from itertools import chain

from bitarray import bitarray
from PIL import Image

from .exceptions import ImageConversionError
from .filters import limits
from .types.native import Array, Stream, HexString, apply_filter_multi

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

    def _bilevel_data(self, size):
        """ Data of a CCITT or mask image: one bit per pixel, rows padded to a whole byte.
            Short data is padded with zeros like it is for the other images, but the data of a
            passthrough filter (JBIG2Decode) says nothing about the bitmap and cannot be padded. """
        expected_size = (size[0] + 7) // 8 * size[1]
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
        return data.translate(_INVERT_BYTES) if self._has_inverted_decode() else data

    def _has_inverted_decode(self):
        decode = self.Decode
        return isinstance(decode, Array) and len(decode) == 2 and decode[0] == 1 and decode[1] == 0

    def to_Pillow(self):
        """ Converts image into PIL.Image object.

            :return:  PIL.Image instance
            :raises ImageConversionError: if the image cannot be converted, for example when its
                declared size is far larger than the data of the stream or exceeds the Pillow
                decompression bomb limit
        """
        try:
            return self._to_pillow()
        except Image.DecompressionBombError as error:
            raise ImageConversionError(
                "Image is too large for Pillow: {}; recovery_action: skip the image or raise "
                "PIL.Image.MAX_IMAGE_PIXELS".format(error)
            ) from error

    def _to_pillow(self):
        filters = self.Filter
        if not isinstance(filters, Array):
            filters = [filters] if filters else []
        filter = filters[-1] if filters else None
        colorspace = self._expanded_colorspace()

        if filter in DCT_JPX_FILTERS:
            return Image.open(BytesIO(self._jpeg_data(filters)))

        size = self._image_size()
        if filter in CCITT_FILTERS or self.ImageMask:
            img = Image.frombytes("1", size, self._bilevel_data(size))
        elif isinstance(colorspace, Array) and colorspace and colorspace[0] == 'Indexed':
            # FlateDecode and others
            if len(colorspace) < 4:
                raise ImageConversionError(
                    "The Indexed colour space needs a base, hival and a lookup table; "
                    "recovery_action: skip the image"
                )
            base_cs, lookup = colorspace[1], colorspace[3]

            if isinstance(lookup, Stream):
                lookup = lookup.filtered
            elif isinstance(lookup, HexString):
                lookup = lookup.to_bytes()
            if not isinstance(lookup, (bytes, bytearray)):
                raise ImageConversionError(
                    "The Indexed colour space has an unusable lookup table; recovery_action: skip the image")

            img = Image.frombytes("P", size, self._samples_8bit(size, self._indexed_bits(), False))
            palette_mode = self.get_pil_colorspace(base_cs)
            if palette_mode == "L":
                # PIL has no gray palettes
                lookup = bytes(b for value in lookup for b in (value, value, value))
                palette_mode = "RGB"
            try:
                img.putpalette(lookup, palette_mode)
            except (TypeError, ValueError, KeyError) as error:
                raise ImageConversionError(
                    "The base colour space {!r} of the Indexed colour space is not supported; "
                    "recovery_action: skip the image".format(base_cs)
                ) from error
        else:
            if isinstance(colorspace, Array):
                log.debug("Unexpected colorspace: {}".format(colorspace[0] if colorspace else None))
                # ICCBased is resolved by the number of components, the others by their name
                if not colorspace or colorspace[0] != "ICCBased":
                    colorspace = colorspace[0] if colorspace else None
            cs = self.get_pil_colorspace(colorspace)
            if cs in ("L", "RGB", "CMYK"):
                bpc = self._bits_per_component()
            else:
                bpc = 8
            if bpc != 8:
                img = Image.frombytes(cs, size, self._samples_8bit(
                    size, bpc, True, {'RGB': 3, 'CMYK': 4}.get(cs, 1)))
            else:
                raw = self._recover_broken_image_if_necessary(cs, size, bytes(self.filtered))
                img = Image.frombytes(cs, size, raw)
            if cs == "L" and self._has_inverted_decode():
                img = img.point(GRAY_INVERT_TABLE)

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