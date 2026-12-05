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
from ..types.native import HexString, IndirectReference, Name
from . import register_pdf_encodings
from .glyphs import (
    GlyphDiagnostics, GlyphInfo, UnknownGlyphError, escaped_glyph_code,
    font_key, font_metadata, normalize_unknown_glyph_policy,
)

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
                  'Times-Italic', 'Helvetica-Oblique', 'Courier-Oblique', 'Times-BoldItalic', 'Helvetica-BoldOblique',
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


def _is_control_text(text):
    """True for text made of C0 or C1 control characters (no printable text).

    >>> _is_control_text("\\x01"), _is_control_text("A"), _is_control_text("\\xe9")
    (True, False, False)
    """
    return bool(text) and all(
        ch < "\x20" or "\x7f" <= ch < "\xa0" for ch in text
    )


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
        replacements = self._unmapped_replacements(s, on_unmapped)
        result = []
        offset = 0
        code_lengths = self._code_lengths
        fixed_width = None
        if not self._source_code_lengths and len(self._mapped_code_lengths) == 1:
            # No declared codespace and every mapped code has one width
            # (the usual Identity-H font with a ToUnicode map): a string whose
            # length is a multiple of that width is a sequence of such codes.
            # Testing other widths would match the bytes of two neighbouring
            # codes and shift every code after an unmapped one.
            width = self._mapped_code_lengths[0]
            if len(s) % width == 0:
                fixed_width = width
                code_lengths = self._mapped_code_lengths
        while offset < len(s):
            replacement = replacements.get(offset)
            if replacement is not None:
                code_length, value = replacement
                result.append(value)
                offset += code_length
                continue
            remaining = len(s) - offset
            mapped = False
            for code_length in code_lengths:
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

            if remaining < 4 and fixed_width is None:
                result.append(
                    self._encoding_decoder.decode_hexstring(HexString(s[offset:]))
                )
                break

            # Unmapped code. It is consumed whole when its width is known
            # (declared codespace ranges, or one code width in the whole
            # mapping), so the codes that follow stay aligned; otherwise it
            # is read one byte at a time.
            if self._source_code_lengths:
                code = self._source_code(s, offset)
            elif fixed_width is not None:
                code = s[offset:offset + fixed_width]
            else:
                code = s[offset:offset + 2]
            # A code that is a Latin-1 character with leading zero bytes
            # (0041 is "A") decodes as that character. Any other multi-byte
            # code has no such reading, and decoding its bytes one by one
            # would only produce unrelated characters. A control character
            # behind a zero byte (0001) is a glyph index, not text: it is
            # dropped instead of leaking into the extracted text.
            if not code[:-2].strip("0") and code[-2:] != "00":
                text = self._encoding_decoder.decode_hexstring(
                    HexString(code[-2:])
                )
                if len(code) == 2 or not _is_control_text(text):
                    result.append(text)
            offset += len(code)

        return "".join(result)

    def _unmapped_replacements(self, s, callback):
        if callback is None:
            return {}
        replacements = {}
        offset = 0
        while offset < len(s):
            remaining = len(s) - offset
            if self._unicode_mapping:
                mapped_length = self._mapped_length(s, offset, remaining)
                if mapped_length is not None:
                    offset += mapped_length
                    continue
            code = self._source_code(s, offset)
            if not code:
                break
            if self._unicode_mapping:
                replacement = callback(
                    bytes.fromhex(code), cid=None, gid=None
                )
                if replacement is not None:
                    replacements[offset] = (len(code), replacement)
            else:
                cid = self._cid_for_code(code)
                replacement = callback(
                    bytes.fromhex(code), cid=cid, gid=None
                )
                if replacement is not None:
                    replacements[offset] = (len(code), replacement)
            offset += len(code)
        return replacements

    def _mapped_length(self, s, offset, remaining):
        for code_length in self._code_lengths:
            if code_length > remaining:
                break
            code = s[offset:offset + code_length]
            if self.cmap.bf_ranges.get(code) is not None:
                return code_length
        return None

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

    # Built once per decoder: DifferencesCodec() creates a new class and a
    # 256-entry table, so it must not run for every string shown.
    _differences_codec = None

    _named_codec = None

    def decode_hexstring(self, s: HexString, on_unmapped=None):
        return self.decode_string(s.to_bytes(), on_unmapped=on_unmapped)

    def _lookup_named_codec(self):
        """Return the codec of the encoding name and whether its codes are reliable."""
        try:
            return codecs.lookup(self.encoding), True
        except LookupError:
            log.debug("Unsupported encoding {}. Using default {}".format(self.encoding, DEFAULT_ENCODING))
            # A guessed name for a font whose default encoding the spec
            # defines (e.g. non-embedded Helvetica) still decodes Latin
            # text correctly, so its codes are not unknown glyphs.
            reliable = (
                self._font.get("Encoding") is None
                and _has_spec_default_encoding(self._font)
            )
            return codecs.lookup(DEFAULT_ENCODING), reliable

    def decode_string(self, s, on_unmapped=None):
        from ..types.objects import DictBasedObject

        reliable_encoding = True
        if isinstance(self.encoding, str):
            # encoding name, looked up once: a failed lookup is expensive
            named = self._named_codec
            if named is None or named[0] != self.encoding:
                named = self._named_codec = (
                    (self.encoding,) + self._lookup_named_codec()
                )
            codec, reliable_encoding = named[1:]
        elif isinstance(self.encoding, DictBasedObject):
            # Encoding object - See PDF spec PDF32000_2008.pdf p.255 sec 9.6.1
            # Base encoding with differences
            # Type=Encoding is optional. See https://github.com/maxpmaxp/pdfreader/issues/29
            codec = self._differences_codec
            if codec is None:
                codec = self._differences_codec = DifferencesCodec(self.encoding)
        else:
            # This should never happen
            raise TypeError("Unexpected type. Probably a bug: {} type of {}".format(self.encoding, type(self.encoding)))
        if on_unmapped is None:
            return codec.decode(s)[0]

        result = []
        for value in bytearray(s):
            raw_code = bytes(bytearray((value,)))
            decoded = codec.decode(raw_code)[0]
            if reliable_encoding and decoded:
                result.append(decoded)
                continue
            replacement = on_unmapped(raw_code, cid=None, gid=None)
            result.append(decoded if replacement is None else replacement)
        return "".join(result)


class UnmappedSimpleFontDecoder(EncodingDecoder):
    """Legacy fallback that reports spec-defined one-byte simple-font codes."""

    def decode_string(self, s, on_unmapped=None):
        if on_unmapped is None:
            return super(UnmappedSimpleFontDecoder, self).decode_string(s)
        result = []
        for value in bytearray(s):
            raw_code = bytes(bytearray((value,)))
            replacement = on_unmapped(raw_code, cid=None, gid=None)
            if replacement is None:
                replacement = super(
                    UnmappedSimpleFontDecoder, self
                ).decode_string(raw_code)
            result.append(replacement)
        return "".join(result)


default_decoder = EncodingDecoder(dict(Encoding="latin1"))


_STANDARD_14_LATIN = frozenset([
    "Helvetica", "Helvetica-Bold", "Helvetica-Oblique",
    "Helvetica-BoldOblique", "Times-Roman", "Times-Bold", "Times-Italic",
    "Times-BoldItalic", "Courier", "Courier-Bold", "Courier-Oblique",
    "Courier-BoldOblique",
])
_FONT_FILE_KEYS = ("FontFile", "FontFile2", "FontFile3")
_FLAG_SYMBOLIC = 4
_FLAG_NONSYMBOLIC = 32


def _has_spec_default_encoding(font):
    """Return whether a simple font without ``/Encoding`` has a defined base.

    Non-embedded standard-14 Latin fonts and nonsymbolic TrueType fonts use a
    Latin base encoding when no ``/Encoding`` is given, so their codes are
    resolvable and must not be reported as unknown glyphs. Fonts that rely on
    an embedded font program's built-in encoding stay reportable.
    """
    try:
        descriptor = font.get("FontDescriptor")
        embedded = descriptor is not None and any(
            descriptor.get(key) is not None for key in _FONT_FILE_KEYS
        )
        base_font = str(font.get("BaseFont") or "")
        if len(base_font) > 7 and base_font[6] == "+" \
                and base_font[:6].isalpha() and base_font[:6].isupper():
            base_font = base_font[7:]
        if not embedded and base_font in _STANDARD_14_LATIN:
            return True
        if font.get("Subtype") == "TrueType" and descriptor is not None:
            flags = descriptor.get("Flags")
            return isinstance(flags, int) \
                and bool(flags & _FLAG_NONSYMBOLIC) \
                and not flags & _FLAG_SYMBOLIC
    except (AttributeError, TypeError):
        return False
    return False


_DIRECT_FONT_KEY_LIMIT = 256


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
        glyph_resolver=None,
        unknown_glyph_policy="legacy",
        unknown_glyph_replacement="\ufffd",
        decoder_limit=None,
        cmap_limit=None,
    ):
        self.decoders = create_cache(decoder_limit) \
            if decoders is None else decoders
        self.cmaps = create_cache(cmap_limit) if cmaps is None else cmaps
        if glyph_resolver is not None and not callable(glyph_resolver):
            raise TypeError("glyph_resolver must be callable or None")
        if not isinstance(unknown_glyph_replacement, str):
            raise TypeError("unknown_glyph_replacement must be a string")
        self.glyph_resolver = glyph_resolver
        self.unknown_glyph_policy = normalize_unknown_glyph_policy(
            unknown_glyph_policy
        )
        self.unknown_glyph_replacement = unknown_glyph_replacement
        self._direct_font_keys = {}
        self.glyph_diagnostics = glyph_diagnostics
        if self.glyph_diagnostics is None:
            self.glyph_diagnostics = GlyphDiagnostics(
                enabled=(
                    collect_glyph_diagnostics
                    or self.unknown_glyph_policy == "diagnose"
                )
            )
        elif self.unknown_glyph_policy == "diagnose":
            self.glyph_diagnostics.enabled = True

    @property
    def handles_unmapped(self):
        return (
            self.custom_glyph_handling
            or self.glyph_diagnostics.enabled
        )

    @property
    def custom_glyph_handling(self):
        return (
            self.glyph_resolver is not None
            or self.unknown_glyph_policy != "legacy"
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
                and self.handles_unmapped \
                and font.get("Subtype") != "Type0" \
                and not _has_spec_default_encoding(font):
            decoder = UnmappedSimpleFontDecoder(
                dict(Encoding="latin1")
            )
        self.decoders[key] = (font, decoder)
        return decoder

    def clear(self):
        self.decoders.clear()
        self.cmaps.clear()
        self._direct_font_keys.clear()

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
        info = self.glyph_info(
            font,
            raw_code,
            resource_name=resource_name,
            page_number=page_number,
            reference=reference,
            cid=cid,
            gid=gid,
        )
        return self.glyph_diagnostics.record(info)

    def _font_key(self, font, reference):
        # Direct (non-indirect) fonts are keyed by a digest of their whole
        # dictionary, which is expensive to rebuild for every occurrence.
        # Memoize per font object; the entry keeps the font alive so its id
        # cannot be reused.
        if isinstance(reference, IndirectReference):
            return font_key(font, reference=reference)
        entry = self._direct_font_keys.get(id(font))
        if entry is not None and entry[0] is font:
            return entry[1]
        key = font_key(font)
        if len(self._direct_font_keys) >= _DIRECT_FONT_KEY_LIMIT:
            self._direct_font_keys.clear()
        self._direct_font_keys[id(font)] = (font, key)
        return key

    def glyph_info(
        self,
        font,
        raw_code,
        resource_name=None,
        page_number=None,
        reference=None,
        cid=None,
        gid=None,
    ):
        """Build structured context for an unresolved font code."""
        font_name, font_subtype, font_encoding = font_metadata(font)
        return GlyphInfo(
            self._font_key(font, reference),
            raw_code,
            font_name=font_name,
            font_subtype=font_subtype,
            font_encoding=font_encoding,
            resource_name=resource_name,
            page_number=page_number,
            cid=cid,
            gid=gid,
        )

    def resolve_unmapped(
        self,
        font,
        raw_code,
        resource_name=None,
        page_number=None,
        reference=None,
        cid=None,
        gid=None,
    ):
        """Resolve an unknown code or apply the configured output policy."""
        info = self.glyph_info(
            font,
            raw_code,
            resource_name=resource_name,
            page_number=page_number,
            reference=reference,
            cid=cid,
            gid=gid,
        )
        self.glyph_diagnostics.record(info)
        if self.glyph_resolver is not None:
            replacement = self.glyph_resolver(info)
            if replacement is not None:
                if not isinstance(replacement, str):
                    raise TypeError(
                        "glyph_resolver must return a string or None"
                    )
                return replacement
        if self.unknown_glyph_policy == "replace":
            return self.unknown_glyph_replacement
        if self.unknown_glyph_policy == "escape":
            return escaped_glyph_code(raw_code)
        if self.unknown_glyph_policy == "raise":
            raise UnknownGlyphError(info)
        return None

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
