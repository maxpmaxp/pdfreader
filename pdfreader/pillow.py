import logging
log = logging.getLogger(__name__)

from io import BytesIO

from bitarray import bitarray
from PIL import Image

from .exceptions import ImageConversionError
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
GRAY_INVERT_TABLE = tuple(range(255, -1, -1))


class PILImageMixin(object):

    @property
    def decoded(self):
        stream = bitarray()
        stream.frombytes(self.filtered)
        values = []
        # Used for masks and CCITT images (1 bit); /BitsPerComponent is optional for image masks
        bpc = self.BitsPerComponent or 1
        for i in range(0, len(stream), bpc):
            component = stream[i:i + bpc]
            component.reverse()
            component.fill()
            component.reverse()
            index = int.from_bytes(component.tobytes(), 'big')
            # Decode attr is optional
            values.append(self.Decode[index] if self.Decode else index)
        return values

    @staticmethod
    def get_pil_colorspace(pdf_cs):
        if isinstance(pdf_cs, Array) and pdf_cs[0] == "ICCBased":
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

    def _samples_8bit(self, size, bits, scale):
        """ Decoded samples of a single component as one byte per sample.

            Samples of 1, 2 and 4 bits are packed in a row, every row is padded to a whole byte.
            With scale they are stretched to the 0..255 range, otherwise they are kept as is (indexes).
            Of 16 bit samples the most significant byte is used.
            Broken data is truncated or padded with zeros like it is for 8 bit images. """
        width, height = size
        row_bytes = (width * bits + 7) // 8
        expected_size = row_bytes * height
        raw = bytes(self.filtered)[:expected_size]
        raw += bytes(expected_size - len(raw))
        if bits == 16:
            return raw[::2]
        per_byte = 8 // bits
        mask = (1 << bits) - 1
        factor = 255 // mask if scale else 1
        table = [bytes(((value >> (8 - bits * (i + 1))) & mask) * factor for i in range(per_byte))
                 for value in range(256)]
        rows = []
        for start in range(0, expected_size, row_bytes):
            row = b"".join(table[value] for value in raw[start:start + row_bytes])
            rows.append(row[:width])
        return b"".join(rows)

    def _has_inverted_decode(self):
        decode = self.Decode
        return isinstance(decode, Array) and len(decode) == 2 and decode[0] == 1 and decode[1] == 0

    def to_Pillow(self):
        """ Converts image into PIL.Image object.

            :return:  PIL.Image instance
        """
        size = self.Width, self.Height
        filters = self.Filter
        if not isinstance(filters, Array):
            filters = [filters] if filters else []
        filter = filters[-1] if filters else None
        bpc = self.BitsPerComponent or 8
        colorspace = self._expanded_colorspace()

        if filter in DCT_JPX_FILTERS:
            img = Image.open(BytesIO(self._jpeg_data(filters)))
        elif filter in CCITT_FILTERS or self.ImageMask:
            img = Image.frombytes("1", size, bitarray(self.decoded).tobytes())
        elif isinstance(colorspace, Array) and colorspace[0] == 'Indexed':
            # FlateDecode and others
            base_cs, lookup = colorspace[1], colorspace[3]

            if isinstance(lookup, Stream):
                lookup = lookup.filtered
            elif isinstance(lookup, HexString):
                lookup = lookup.to_bytes()

            if bpc in (1, 2, 4):
                img = Image.frombytes("P", size, self._samples_8bit(size, bpc, False))
            else:
                img = Image.new("P", size)
                img.frombytes(self.filtered)
            palette_mode = self.get_pil_colorspace(base_cs)
            if palette_mode == "L":
                # PIL has no gray palettes
                lookup = bytes(b for value in bytes(lookup) for b in (value, value, value))
                palette_mode = "RGB"
            img.putpalette(lookup, palette_mode)
        else:
            if isinstance(colorspace, Array):
                log.debug("Unexpected colorspace: {}".format(colorspace[0]))
                # ICCBased is resolved by the number of components, the others by their name
                colorspace = colorspace if colorspace[0] == "ICCBased" else colorspace[0]
            cs = self.get_pil_colorspace(colorspace)
            if cs == "L" and bpc in (1, 2, 4, 16):
                img = Image.frombytes(cs, size, self._samples_8bit(size, bpc, True))
            else:
                raw = self._recover_broken_image_if_necessary(cs, size, bytes(self.filtered))
                img = Image.frombytes(cs, size, raw)
            if cs == "L" and self._has_inverted_decode():
                img = img.point(GRAY_INVERT_TABLE)

        return img

    def _recover_broken_image_if_necessary(self, cs, size, raw):
        n_pixels = size[0] * size[1]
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