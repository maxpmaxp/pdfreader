import codecs
import logging
log = logging.getLogger(__name__)
try:
    from importlib import resources
    resources.files
except (ImportError, AttributeError):
    import importlib_resources as resources

from io import BytesIO

from ..codecs.differences import DifferencesCodec
from ..constants import DEFAULT_ENCODING, predefined_cmap_names
from ..parsers.cmap import CMapParser
from ..types.native import HexString, Name
from . import register_pdf_encodings

register_pdf_encodings()


class PredefinedCmaps(object):
    """
    Load and cache the predefined character maps bundled with the package.

    >>> cmap = PredefinedCmaps.get('H')
    >>> cmap is PredefinedCmaps.get('H')
    True
    """
    _cache = {}

    @staticmethod
    def _load(name):
        from ..parsers import CMapParser
        fname = predefined_cmap_names[name]
        with resources.files('pdfreader.codecs').joinpath('cmaps/{}'.format(fname)).open('rb') as fd:
            return CMapParser(fd).cmap()

    @staticmethod
    def get(name):
        if name not in PredefinedCmaps._cache:
            PredefinedCmaps._cache[name] = PredefinedCmaps._load(name)
        return PredefinedCmaps._cache[name]


def _guess_encoding_by_font_name(name):
    """ Try to guess encoding from font name if it is one of 14 PostScript predefined or some other
        PDF can recognize.
    """
    encoding = None
    if name == 'Symbol':
        # ToDo: It must be cp1038 decoder, which is missing now. it's one of predefined PostScript fonts
        log.debug("Symbol (aka cp1038) codec not implemented")
        encoding = 'Identity-H'
    elif name in ('Times-Roman', 'Helvetica', 'Courier', 'Symbol', 'Times-Bold', 'Helvetica-Bold', 'Courier-Bold',
                  'Times-Italic', 'Helvetica-Qblique', 'Courier-Oblique', 'Times-BoldItalic', 'Helvetica-BoldOblique',
                  'Courier-BoldOblique', 'ZapfDingbats'):
        # Predefined PostScript fonts
        encoding = 'Identity-H'
    return encoding


def _get_cmap_encoding(font, cmap_resolver=None):
    cmap = encoding = None
    explicit_cmap = font.get("ToUnicode")
    explicit_encoding = font.get('Encoding')
    is_predefined_cmap = isinstance(explicit_encoding, Name) and explicit_encoding in predefined_cmap_names
    if bool(explicit_cmap):
        if cmap_resolver is None:
            cmap = CMapParser(BytesIO(explicit_cmap.filtered)).cmap()
        else:
            cmap = cmap_resolver(explicit_cmap)
    elif is_predefined_cmap:
        # Get predefined cmap by name
        cmap = PredefinedCmaps.get(explicit_encoding)

    if not is_predefined_cmap:
        encoding = explicit_encoding

    if cmap is None and encoding is None:
        encoding = _guess_encoding_by_font_name(font.get('BaseFont'))

    return cmap, encoding


class BaseDecoder(object):
    def __init__(self, font, resolved=None):
        self._font = font
        if resolved is None:
            resolved = _get_cmap_encoding(font)
        self.cmap, self.encoding = resolved

    def decode_string(self, s):
        raise NotImplementedError()

    def decode_hexstring(self, s: HexString):
        raise NotImplementedError()


class CMAPDecoder(BaseDecoder):
    """

    >>> import pdfreader.codecs.decoder
    >>> font = dict(Encoding=Name("Identity-V"))
    >>> decoder = CMAPDecoder(font)
    >>> decoder.decode_hexstring('004100420043003100320033')
    'ABC123'

    >>> from unittest.mock import Mock, patch
    >>> cmap = Mock()
    >>> cmap.bf_ranges = {'0001': 'A', '0002': 'B', '0003': 'C', '0004': '1',  '0005': '2',  '0006': '3'}
    >>> with patch.object(pdfreader.codecs.decoder, '_get_cmap_encoding', return_value=(cmap, None)) as _:
    ...     decoder = CMAPDecoder(Mock())
    ...     decoder.decode_hexstring('000100020003000400050006')
    'ABC123'

    Missing char codes must be converted as 00-FF characters (69 - "i" is missing)

    >>> cmap = Mock()
    >>> cmap.bf_ranges = {'20': ' ', '55': 'U', '6E': 'n', '74': 't',  '65': 'e',  '64': 'd'}
    >>> with patch.object(pdfreader.codecs.decoder, '_get_cmap_encoding', return_value=(cmap, None)) as _:
    ...     decoder = CMAPDecoder(Mock())
    ...     decoder.decode_hexstring('20556E69746564')
    ' United'


    """

    def __init__(self, font, resolved=None):
        super(CMAPDecoder, self).__init__(font, resolved=resolved)
        if self.encoding:
            self._encoding_decoder = EncodingDecoder(dict(Encoding=self.encoding))
        else:
            self._encoding_decoder = default_decoder
        code_lengths = {2, 4}
        mapped_lengths = getattr(self.cmap.bf_ranges, "code_lengths", None)
        if isinstance(mapped_lengths, (list, tuple, set)):
            code_lengths.update(
                length for length in mapped_lengths
                if length > 0 and length % 2 == 0
            )
        elif isinstance(self.cmap.bf_ranges, dict):
            code_lengths.update(
                len(code) for code in self.cmap.bf_ranges
                if len(code) > 0 and len(code) % 2 == 0
            )
        codespace_ranges = getattr(self.cmap, "codespace_ranges", None)
        ranges = getattr(codespace_ranges, "ranges", None)
        if isinstance(ranges, list):
            code_lengths.update(len(item.begin) for item in ranges)
        self._code_lengths = sorted(code_lengths)

    def decode_hexstring(self, s: HexString):
        result = []
        offset = 0
        while offset < len(s):
            remaining = len(s) - offset
            mapped = False
            for code_length in self._code_lengths:
                if code_length > remaining:
                    break
                code = s[offset:offset + code_length]
                try:
                    result.append(self.cmap.bf_ranges[code])
                except KeyError:
                    continue
                offset += code_length
                mapped = True
                break
            if mapped:
                continue

            if remaining < 4:
                result.append(
                    self._encoding_decoder.decode_hexstring(HexString(s[offset:]))
                )
                break

            code = s[offset:offset + 2]
            if code != "00":
                result.append(
                    self._encoding_decoder.decode_hexstring(HexString(code))
                )
            offset += 2

        return "".join(result)

    def decode_string(self, s):
        s_hex = HexString(s.hex().upper())
        return self.decode_hexstring(s_hex)


class EncodingDecoder(BaseDecoder):

    def decode_hexstring(self, s: HexString):
        return self.decode_string(s.to_bytes())

    def decode_string(self, s):
        from ..types.objects import DictBasedObject

        if isinstance(self.encoding, str):
            # encoding name
            try:
                codec = codecs.lookup(self.encoding)
            except LookupError:
                log.debug("Unsupported encoding {}. Using default {}".format(self.encoding, DEFAULT_ENCODING))
                codec = codecs.lookup(DEFAULT_ENCODING)
        elif isinstance(self.encoding, DictBasedObject):
            # Encoding object - See PDF spec PDF32000_2008.pdf p.255 sec 9.6.1
            # Base encoding with differences
            # Type=Encoding is optional. See https://github.com/maxpmaxp/pdfreader/issues/29
            codec = DifferencesCodec(self.encoding)
        else:
            # This should never happen
            raise TypeError("Unexpected type. Probably a bug: {} type of {}".format(self.encoding, type(self.encoding)))
        return codec.decode(s)[0]


default_decoder = EncodingDecoder(dict(Encoding="latin1"))


class DecoderCache(object):
    """Document-local cache of font decoders and parsed ``ToUnicode`` maps.

    Cache entries use object identity because resource names are page-local and
    different names can refer to the same underlying font object. Optional
    mutable mappings make cache policy replaceable without changing decoder
    construction or the public viewer API.

    >>> cache = DecoderCache()
    >>> font = dict(Encoding=Name("Identity-H"))
    >>> cache.get_decoder(font) is cache.get_decoder(font)
    True
    >>> cache.get_decoder(font) is cache.get_decoder(dict(font))
    False
    """

    def __init__(self, decoders=None, cmaps=None):
        self.decoders = {} if decoders is None else decoders
        self.cmaps = {} if cmaps is None else cmaps

    def get_cmap(self, stream):
        key = id(stream)
        entry = self.cmaps.get(key)
        if entry is not None and entry[0] is stream:
            return entry[1]

        cmap = CMapParser(BytesIO(stream.filtered)).cmap()
        self.cmaps[key] = (stream, cmap)
        return cmap

    def get_decoder(self, font):
        key = id(font)
        entry = self.decoders.get(key)
        if entry is not None and entry[0] is font:
            return entry[1]

        decoder = _build_decoder(font, cmap_resolver=self.get_cmap)
        self.decoders[key] = (font, decoder)
        return decoder

    def clear(self):
        self.decoders.clear()
        self.cmaps.clear()


def _build_decoder(font, cmap_resolver=None):
    cmap, encoding = _get_cmap_encoding(font, cmap_resolver=cmap_resolver)
    resolved = cmap, encoding
    if cmap:
        decoder = CMAPDecoder(font, resolved=resolved)
    elif encoding:
        decoder = EncodingDecoder(font, resolved=resolved)
    else:
        # Encoding can be defined as a part of PostScript Font program, which is not supported.
        # Anyway, let's try do decode somehow.
        log.debug("Can't build Decoder for font {}. Trying to use default.".format(font))
        decoder = default_decoder
    return decoder


def Decoder(font, cache=None):
    if cache is not None:
        return cache.get_decoder(font)
    return _build_decoder(font)


if __name__ == "__main__":
    import doctest
    doctest.testmod()
