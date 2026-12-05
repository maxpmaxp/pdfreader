import codecs
import weakref

from typing import Tuple

from .agl import AGL
from .zapfdingbatsgl import ZAPFDINGBATS_GL


# Glyph name -> string results, per codec class. The keys are weak so the
# classes DifferencesCodec() builds (one per font) do not stay alive, with
# their tables, for as long as the process runs.
_cache = weakref.WeakKeyDictionary()

# Code -> string results of Codec.decode(), per codec class, built on demand.
_byte_cache = weakref.WeakKeyDictionary()

_REPLACEMENT_CHARACTER = "\ufffd"


def _code_point(value):
    """Return the character for a code point; a lone surrogate gives U+FFFD."""
    if 0xD800 <= value <= 0xDFFF:
        return _REPLACEMENT_CHARACTER
    return chr(value)


class Codec(object):

    encode_table = NotImplemented
    decode_table = NotImplemented
    name = NotImplemented
    use_ZapfDingbats = False

    @classmethod
    def glyph_name_to_string(cls, name):
        """
            See https://github.com/adobe-type-tools/agl-specification

            >>> from pdfreader.codecs.codec import Codec
            >>> Codec.glyph_name_to_string("Lcommaaccent") == "\\u013B"
            True
            >>> Codec.glyph_name_to_string("uni20AC0308") == "\\u20AC\\u0308"
            True
            >>> Codec.glyph_name_to_string("u1040C") == "\\U0001040C"
            True
            >>> Codec.glyph_name_to_string("uni20ac") == "\\u20AC"
            True
            >>> Codec.glyph_name_to_string("Lcommaaccent_uni20AC0308_u1040C.alternate") == "\\u013B\\u20AC\\u0308\\U0001040C"
            True
            >>> Codec.glyph_name_to_string("Lcommaaccent_uni20AC0308_u1040C.alternate") == "\\u013B\\u20AC\\u0308\\U0001040C"
            True
            >>> Codec.glyph_name_to_string("UnKnowN")
            ''
            >>> Codec.glyph_name_to_string("UnKnowN_uni20ac") == "\\u20AC"
            True
            >>> Codec.glyph_name_to_string("uni0UNK")
            ''
            >>> Codec.glyph_name_to_string("uUNKN")
            ''
            >>> Codec.glyph_name_to_string("uni01")
            ''
            >>> Codec.glyph_name_to_string("u01")
            ''
            >>> Codec.glyph_name_to_string("u1234567")
            ''
            >>> Codec.glyph_name_to_string("uni1234567")
            ''
            >>> Codec.glyph_name_to_string("uni1234567_uni20ac") == "\\u20AC"
            True
            >>> Codec.glyph_name_to_string("uni1234567_uni20ac") == "\\u20AC"
            True
            >>> Codec.glyph_name_to_string("UnKnowN_uni20ac.alternate") == "\\u20AC"
            True
            >>> Codec.glyph_name_to_string("a100")
            ''

        A surrogate code point is not a character: it gives U+FFFD.

            >>> Codec.glyph_name_to_string("uniD83D") == "\\ufffd"
            True
            >>> Codec.glyph_name_to_string("uDE00") == "\\ufffd"
            True
        """
        names = _cache.get(cls)
        if names is None:
            names = _cache[cls] = {}
        if name in names:
            return names[name]

        components = name.split(".")[0].split("_")
        res = ""

        for glyph in components:
            val = ""
            if cls.use_ZapfDingbats and glyph in ZAPFDINGBATS_GL:
                val = ZAPFDINGBATS_GL[glyph]
            elif glyph in AGL:
                val = AGL[glyph]
            elif glyph.startswith("uni") and (len(glyph) - 3) % 4 == 0:
                try:
                    val = "".join([_code_point(int(glyph[i:i+4], 16)) for i in range(3, len(glyph), 4)])
                except ValueError:
                    # char code out of range
                    pass
            elif glyph.startswith("u") and 5 <= len(glyph) <= 7:
                try:
                    val = _code_point(int(glyph[1:], 16))
                except ValueError:
                    # char code out of range
                    pass
            res += val

        names[name] = res
        return res

    @classmethod
    def encode(cls, text: str) -> Tuple[bytes, int]:
        return b''.join(cls.encode_table.get(x, x.encode("latin1", 'replace')) for x in text), len(text)

    @classmethod
    def decode(cls, binary: bytes) -> Tuple[str, int]:
        table = cls.decode_table
        entry = _byte_cache.get(cls)
        if entry is None or entry[0] is not table:
            entry = _byte_cache[cls] = (table, {})
        glyphs = entry[1]
        res = []
        for x in binary:
            glyph = glyphs.get(x)
            if glyph is None:
                if x in table:
                    glyph = cls.glyph_name_to_string(table[x])
                else:
                    # treat unlisted codes as unicode characters
                    glyph = chr(x)
                glyphs[x] = glyph
            res.append(glyph)
        return "".join(res), len(binary)

    @classmethod
    def search(cls, encoding_name):
        normalized = encoding_name.replace("_", "-").lower()
        expected = cls.name.replace("_", "-").lower()
        if normalized != expected:
            return None
        return codecs.CodecInfo(cls.encode, cls.decode, name=cls.name)


class ZapfDingbatsCodec(Codec):
    """
        Supports ZapfDingbats symbol names

        See See https://github.com/adobe-type-tools/agl-specification

        >>> ZapfDingbatsCodec.glyph_name_to_string("a100") == '\\u275E'
        True
        >>> ZapfDingbatsCodec.glyph_name_to_string("a100_Lcommaaccent") == '\\u275E\\u013B'
        True
        >>> ZapfDingbatsCodec.glyph_name_to_string("a100_u013B") == '\\u275E\\u013B'
        True
        >>> ZapfDingbatsCodec.glyph_name_to_string("a100_uni013B") == '\\u275E\\u013B'
        True
        >>> ZapfDingbatsCodec.glyph_name_to_string("a100_uni013B.alternate") == '\\u275E\\u013B'
        True
    """
    use_ZapfDingbats = True


if __name__ == "__main__":
    import doctest
    doctest.testmod()
