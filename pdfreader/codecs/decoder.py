import codecs
import logging
log = logging.getLogger(__name__)
try:
    from importlib import resources
    resources.files
except (ImportError, AttributeError):
    import importlib_resources as resources

from io import BytesIO

from ..cache import create_cache, mapping_cache_statistics

from ..codecs.differences import DifferencesCodec
from ..constants import DEFAULT_ENCODING, predefined_cmap_names
from ..parsers.cmap import CMapParser
from ..types.native import HexString, Name
from . import register_pdf_encodings
from .glyphs import GlyphDiagnostics, GlyphInfo, font_key, font_metadata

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

    def decode_string(self, s, on_unmapped=None):
        raise NotImplementedError()

    def decode_hexstring(self, s: HexString, on_unmapped=None):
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

    def __init__(self, font, resolved=None, unicode_mapping=None):
        supplied_mapping = resolved is not None
        super(CMAPDecoder, self).__init__(font, resolved=resolved)
        if unicode_mapping is None:
            unicode_mapping = supplied_mapping or bool(font.get("ToUnicode"))
        self._unicode_mapping = unicode_mapping
        if self.encoding:
            self._encoding_decoder = EncodingDecoder(dict(Encoding=self.encoding))
        else:
            self._encoding_decoder = default_decoder
        code_lengths = {2, 4}
        mapped_lengths = getattr(self.cmap.bf_ranges, "code_lengths", None)
        if isinstance(mapped_lengths, (list, tuple, set)):
            mapped_lengths = set(
                length for length in mapped_lengths
                if length > 0 and length % 2 == 0
            )
        elif isinstance(self.cmap.bf_ranges, dict):
            mapped_lengths = set(
                len(code) for code in self.cmap.bf_ranges
                if len(code) > 0 and len(code) % 2 == 0
            )
        else:
            mapped_lengths = set()
        code_lengths.update(mapped_lengths)
        self._codespace_ranges = getattr(self.cmap, "codespace_ranges", None)
        ranges = getattr(self._codespace_ranges, "ranges", None)
        if isinstance(ranges, list):
            code_lengths.update(len(item.begin) for item in ranges)
        self._code_lengths = sorted(code_lengths)
        self._source_code_lengths = sorted(set(
            len(item.begin) for item in ranges
        )) if isinstance(ranges, list) else []
        self._mapped_code_lengths = sorted(mapped_lengths)

    def decode_hexstring(self, s: HexString, on_unmapped=None):
        if on_unmapped is not None:
            self._report_unmapped(s, on_unmapped)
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

    def _report_unmapped(self, s, callback):
        offset = 0
        while offset < len(s):
            code = self._source_code(s, offset)
            if not code:
                break
            if self._unicode_mapping:
                mapped = self.cmap.bf_ranges.get(code)
                if mapped is None:
                    callback(bytes.fromhex(code), cid=None, gid=None)
            else:
                cid = self._cid_for_code(code)
                callback(bytes.fromhex(code), cid=cid, gid=None)
            offset += len(code)

    def _cid_for_code(self, code):
        cid_ranges = getattr(self.cmap, "cid_ranges", None)
        if cid_ranges is None:
            return None
        mapped = cid_ranges.get(code)
        return ord(mapped) if mapped is not None and len(mapped) == 1 else None

    def _source_code(self, s, offset):
        remaining = len(s) - offset
        if self._source_code_lengths:
            for code_length in self._source_code_lengths:
                if code_length > remaining:
                    break
                code = s[offset:offset + code_length]
                if code in self._codespace_ranges:
                    return code
        elif len(self._mapped_code_lengths) == 1:
            code_length = self._mapped_code_lengths[0]
            if code_length <= remaining:
                return s[offset:offset + code_length]
        return s[offset:offset + min(2, remaining)]

    def decode_string(self, s, on_unmapped=None):
        s_hex = HexString(s.hex().upper())
        return self.decode_hexstring(s_hex, on_unmapped=on_unmapped)


class EncodingDecoder(BaseDecoder):

    def decode_hexstring(self, s: HexString, on_unmapped=None):
        return self.decode_string(s.to_bytes(), on_unmapped=on_unmapped)

    def decode_string(self, s, on_unmapped=None):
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


class UnmappedSimpleFontDecoder(EncodingDecoder):
    """Legacy fallback that reports spec-defined one-byte simple-font codes."""

    def decode_string(self, s, on_unmapped=None):
        if on_unmapped is not None:
            for value in bytearray(s):
                on_unmapped(bytes(bytearray((value,))), cid=None, gid=None)
        return super(UnmappedSimpleFontDecoder, self).decode_string(s)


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

    def __init__(
        self,
        decoders=None,
        cmaps=None,
        collect_glyph_diagnostics=False,
        glyph_diagnostics=None,
        decoder_limit=None,
        cmap_limit=None,
    ):
        self.decoders = create_cache(decoder_limit) \
            if decoders is None else decoders
        self.cmaps = create_cache(cmap_limit) if cmaps is None else cmaps
        self.glyph_diagnostics = glyph_diagnostics
        if self.glyph_diagnostics is None:
            self.glyph_diagnostics = GlyphDiagnostics(
                enabled=collect_glyph_diagnostics
            )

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
        if decoder is default_decoder \
                and self.glyph_diagnostics.enabled \
                and font.get("Subtype") != "Type0":
            decoder = UnmappedSimpleFontDecoder(
                dict(Encoding="latin1")
            )
        self.decoders[key] = (font, decoder)
        return decoder

    def clear(self):
        self.decoders.clear()
        self.cmaps.clear()

    def record_unmapped(
        self,
        font,
        raw_code,
        resource_name=None,
        page_number=None,
        reference=None,
        cid=None,
        gid=None,
    ):
        """Record an unresolved code without retaining the resolved font."""
        if not self.glyph_diagnostics.enabled:
            return None
        font_name, font_subtype, font_encoding = font_metadata(font)
        info = GlyphInfo(
            font_key(font, reference=reference),
            raw_code,
            font_name=font_name,
            font_subtype=font_subtype,
            font_encoding=font_encoding,
            resource_name=resource_name,
            page_number=page_number,
            cid=cid,
            gid=gid,
        )
        return self.glyph_diagnostics.record(info)

    @staticmethod
    def _statistics(mapping):
        return mapping_cache_statistics(mapping)

    @property
    def statistics(self):
        return {
            "decoders": self._statistics(self.decoders),
            "cmaps": self._statistics(self.cmaps),
        }


def _build_decoder(font, cmap_resolver=None):
    cmap, encoding = _get_cmap_encoding(font, cmap_resolver=cmap_resolver)
    resolved = cmap, encoding
    if cmap:
        decoder = CMAPDecoder(
            font,
            resolved=resolved,
            unicode_mapping=bool(font.get("ToUnicode")),
        )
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
