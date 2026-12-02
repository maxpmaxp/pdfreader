import codecs
import unittest
from unittest.mock import Mock, patch

from . import decoder
from .glyphs import GlyphDiagnostics, UnknownGlyphError
from ..types.native import Name
from ..types.objects import Encoding


class DecoderConstructionTests(unittest.TestCase):

    def test_decoder_discovers_encoding_once(self):
        cmap = Mock()
        with patch.object(decoder, '_get_cmap_encoding',
                          return_value=(cmap, None)) as resolver:
            result = decoder.Decoder({})

        self.assertIsInstance(result, decoder.CMAPDecoder)
        resolver.assert_called_once_with({}, cmap_resolver=None)

    def test_uncached_decoder_parses_explicit_cmap(self):
        stream = Mock()
        stream.filtered = b'cmap'

        with patch.object(decoder, 'CMapParser') as parser_class:
            parser_class.return_value.cmap.return_value = Mock()
            result = decoder.Decoder(dict(ToUnicode=stream))

        self.assertIsInstance(result, decoder.CMAPDecoder)
        parser_class.assert_called_once()

    def test_unknown_named_encoding_uses_default_codec(self):
        result = decoder.EncodingDecoder(
            dict(Encoding='not-a-real-codec')
        ).decode_string(b'abc')

        self.assertEqual(result, 'abc')

    def test_registered_pdf_codecs_respect_requested_encoding(self):
        self.assertEqual(codecs.lookup('WinAnsiEncoding').name,
                         'WinAnsiEncoding')
        self.assertEqual(codecs.lookup('StandardEncoding').name,
                         'StandardEncoding')
        self.assertEqual(codecs.lookup('MacRomanEncoding').name,
                         'MacRomanEncoding')
        self.assertEqual(codecs.lookup('PDFDocEncoding').name,
                         'PDFDocEncoding')

    def test_standard_encoding_bypasses_unknown_glyph_callback(self):
        calls = []
        result = decoder.EncodingDecoder(
            dict(Encoding='WinAnsiEncoding')
        ).decode_string(
            b'A',
            on_unmapped=lambda code, **unused: calls.append(code) or 'X',
        )

        self.assertEqual(result, 'A')
        self.assertEqual(calls, [])

    def test_differences_mapping_bypasses_unknown_glyph_callback(self):
        document = Mock()
        document.build.side_effect = lambda value, lazy=True: value
        encoding = Encoding(document, {
            'BaseEncoding': 'WinAnsiEncoding',
            'Differences': [65, 'Aring'],
        })
        calls = []
        result = decoder.EncodingDecoder(
            dict(Encoding=encoding)
        ).decode_string(
            b'A',
            on_unmapped=lambda code, **unused: calls.append(code) or 'X',
        )

        self.assertEqual(result, '\u00c5')
        self.assertEqual(calls, [])

    def test_unknown_differences_glyph_uses_callback(self):
        document = Mock()
        document.build.side_effect = lambda value, lazy=True: value
        encoding = Encoding(document, {
            'BaseEncoding': 'WinAnsiEncoding',
            'Differences': [65, 'NotARealGlyph'],
        })
        calls = []
        result = decoder.EncodingDecoder(
            dict(Encoding=encoding)
        ).decode_string(
            b'A',
            on_unmapped=lambda code, **unused: calls.append(code) or 'X',
        )

        self.assertEqual(result, 'X')
        self.assertEqual(calls, [b'A'])

    def test_unsupported_named_encoding_uses_callback(self):
        calls = []
        result = decoder.EncodingDecoder(
            dict(Encoding='not-a-real-codec')
        ).decode_string(
            b'A',
            on_unmapped=lambda code, **unused: calls.append(code) or 'X',
        )

        self.assertEqual(result, 'X')
        self.assertEqual(calls, [b'A'])


class DecoderCacheTests(unittest.TestCase):

    def test_accepts_an_empty_shared_diagnostics_collection(self):
        diagnostics = GlyphDiagnostics(enabled=True)

        cache = decoder.DecoderCache(glyph_diagnostics=diagnostics)

        self.assertIs(cache.glyph_diagnostics, diagnostics)

    def test_reuses_decoder_by_font_identity(self):
        cache = decoder.DecoderCache()
        font = dict(Encoding=Name('Identity-H'))

        self.assertIs(cache.get_decoder(font), cache.get_decoder(font))
        self.assertIsNot(cache.get_decoder(font),
                         cache.get_decoder(dict(font)))

    def test_parses_shared_to_unicode_stream_once(self):
        stream = Mock()
        stream.filtered = b'cmap'
        first_font = dict(ToUnicode=stream)
        second_font = dict(ToUnicode=stream)
        cmap = Mock()

        with patch.object(decoder, 'CMapParser') as parser_class:
            parser_class.return_value.cmap.return_value = cmap
            cache = decoder.DecoderCache()
            first = cache.get_decoder(first_font)
            second = cache.get_decoder(second_font)

        self.assertIs(first.cmap, cmap)
        self.assertIs(second.cmap, cmap)
        self.assertIsNot(first, second)
        parser_class.assert_called_once()
        self.assertEqual(parser_class.call_args[0][0].getvalue(), b'cmap')

    def test_cmap_cache_can_evict_and_reparse(self):
        stream = Mock()
        stream.filtered = b'cmap'
        cmaps = {}
        cache = decoder.DecoderCache(cmaps=cmaps)

        with patch.object(decoder, 'CMapParser') as parser_class:
            parser_class.return_value.cmap.return_value = Mock()
            cache.get_decoder(dict(ToUnicode=stream))
            cmaps.clear()
            cache.get_decoder(dict(ToUnicode=stream))

        self.assertEqual(parser_class.call_count, 2)

    def test_separate_document_caches_do_not_share_maps(self):
        stream = Mock()
        stream.filtered = b'cmap'

        with patch.object(decoder, 'CMapParser') as parser_class:
            parser_class.return_value.cmap.return_value = Mock()
            decoder.DecoderCache().get_decoder(dict(ToUnicode=stream))
            decoder.DecoderCache().get_decoder(dict(ToUnicode=stream))

        self.assertEqual(parser_class.call_count, 2)

    def test_clear_discards_decoder_and_cmap_entries(self):
        cache = decoder.DecoderCache()
        cache.decoders[1] = object()
        cache.cmaps[2] = object()

        cache.clear()

        self.assertEqual(cache.decoders, {})
        self.assertEqual(cache.cmaps, {})

    def test_caches_default_decoder_for_unknown_font(self):
        cache = decoder.DecoderCache()
        font = {}

        first = cache.get_decoder(font)
        second = cache.get_decoder(font)

        self.assertIs(first, decoder.default_decoder)
        self.assertIs(second, first)

    def test_enabled_diagnostics_report_unknown_simple_font_bytes(self):
        cache = decoder.DecoderCache(collect_glyph_diagnostics=True)
        font = dict(Subtype='Type1', BaseFont='MissingMap')
        result = cache.get_decoder(font)
        codes = []

        text = result.decode_string(
            b'AB',
            on_unmapped=lambda code, **unused: codes.append(code),
        )

        self.assertEqual(text, 'AB')
        self.assertEqual(codes, [b'A', b'B'])

    def test_custom_resolver_receives_font_specific_context(self):
        observed = []
        cache = decoder.DecoderCache(
            glyph_resolver=lambda info: observed.append(info) or "mapped"
        )
        font = dict(Subtype='Type1', BaseFont='MissingMap')

        result = cache.resolve_unmapped(font, b'\x02', resource_name='F1')

        self.assertEqual(result, "mapped")
        self.assertEqual(observed[0].font_name, 'MissingMap')
        self.assertEqual(observed[0].resource_name, 'F1')

    def test_missing_simple_font_map_uses_custom_resolver(self):
        cache = decoder.DecoderCache(glyph_resolver=lambda info: 'X')
        font = dict(Subtype='Type1', BaseFont='MissingMap')
        result = cache.get_decoder(font)

        text = result.decode_string(
            b'AB',
            on_unmapped=lambda raw_code, **values: cache.resolve_unmapped(
                font, raw_code, **values
            ),
        )

        self.assertEqual(text, 'XX')

    def test_resolver_none_falls_through_to_selected_policy(self):
        cache = decoder.DecoderCache(
            glyph_resolver=lambda info: None,
            unknown_glyph_policy='escape',
        )

        result = cache.resolve_unmapped({}, b'\x80\x05')

        self.assertEqual(result, "\\x80\\x05")

    def test_replace_policy_uses_configured_string(self):
        cache = decoder.DecoderCache(
            unknown_glyph_policy='replace',
            unknown_glyph_replacement='[unknown]',
        )

        self.assertEqual(
            cache.resolve_unmapped({}, b'\x02'),
            '[unknown]',
        )

    def test_diagnose_policy_enables_legacy_diagnostics(self):
        cache = decoder.DecoderCache(unknown_glyph_policy='diagnose')

        result = cache.resolve_unmapped({}, b'\x02')

        self.assertIsNone(result)
        self.assertEqual(len(cache.glyph_diagnostics), 1)

    def test_raise_policy_includes_structured_context(self):
        cache = decoder.DecoderCache(unknown_glyph_policy='raise')

        with self.assertRaises(UnknownGlyphError) as raised:
            cache.resolve_unmapped(
                dict(BaseFont='MissingMap'),
                b'\x02',
                resource_name='F1',
            )

        self.assertEqual(raised.exception.glyph.font_name, 'MissingMap')
        self.assertEqual(raised.exception.glyph.code_hex, '02')

    def test_rejects_invalid_resolver_and_replacement(self):
        with self.assertRaises(TypeError):
            decoder.DecoderCache(glyph_resolver='not callable')
        with self.assertRaises(TypeError):
            decoder.DecoderCache(unknown_glyph_replacement=None)

    def test_rejects_invalid_resolver_result(self):
        cache = decoder.DecoderCache(glyph_resolver=lambda info: 42)

        with self.assertRaises(TypeError):
            cache.resolve_unmapped({}, b'\x02')

    def test_diagnostics_survive_decoder_cache_clear(self):
        cache = decoder.DecoderCache(collect_glyph_diagnostics=True)
        font = dict(Subtype='Type1', BaseFont='MissingMap')
        cache.record_unmapped(font, b'A')

        cache.clear()
        cache.record_unmapped(dict(font), b'A')

        diagnostic = next(iter(cache.glyph_diagnostics))
        self.assertEqual(diagnostic.count, 2)
        self.assertEqual(len(cache.glyph_diagnostics), 1)

    def test_bounded_decoder_and_cmap_caches_evict_independently(self):
        first_stream = Mock()
        first_stream.filtered = b'first'
        second_stream = Mock()
        second_stream.filtered = b'second'
        cache = decoder.DecoderCache(decoder_limit=1, cmap_limit=1)

        with patch.object(decoder, 'CMapParser') as parser_class:
            parser_class.return_value.cmap.side_effect = [Mock(), Mock(), Mock()]
            first = cache.get_decoder(dict(ToUnicode=first_stream))
            cache.get_decoder(dict(ToUnicode=second_stream))
            reloaded = cache.get_decoder(dict(ToUnicode=first_stream))

        self.assertIsNot(first, reloaded)
        self.assertEqual(3, parser_class.call_count)
        self.assertEqual(1, len(cache.decoders))
        self.assertEqual(1, len(cache.cmaps))
        self.assertEqual(2, cache.statistics['decoders']['evictions'])
        self.assertEqual(2, cache.statistics['cmaps']['evictions'])


if __name__ == '__main__':
    unittest.main()
