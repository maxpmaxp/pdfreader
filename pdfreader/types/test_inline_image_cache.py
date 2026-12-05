import unittest
import zlib
from unittest import mock

from ..types import content
from ..types.content import InlineImage
from ..types.native import Name


class TestInlineImageFilteredCache(unittest.TestCase):

    def setUp(self):
        self.raw = bytes(range(16))
        self.image = InlineImage(
            {'W': 4, 'H': 4, 'CS': Name('G'), 'BPC': 8, 'F': Name('Fl')}, zlib.compress(self.raw))

    def decodes(self):
        return mock.patch.object(content, 'apply_filter_multi', wraps=content.apply_filter_multi)

    def test_decoded_once_for_repeated_conversions(self):
        with self.decodes() as decoder:
            for _ in range(3):
                self.assertEqual(self.image.to_Pillow().tobytes(), self.raw)
        self.assertEqual(decoder.call_count, 1)

    def test_decoded_again_after_a_change(self):
        with self.decodes() as decoder:
            self.image.filtered
            self.image.dictionary['DP'] = {'Predictor': 1}
            self.image.filtered
            self.image.data = zlib.compress(b'x')
            self.assertEqual(self.image.filtered, b'x')
        self.assertEqual(decoder.call_count, 3)

    def test_large_results_are_not_kept(self):
        with self.decodes() as decoder, mock.patch.object(content, '_MAX_CACHED_FILTERED_SIZE', 8):
            self.assertEqual(self.image.filtered, self.raw)
            self.assertEqual(self.image.filtered, self.raw)
        self.assertEqual(decoder.call_count, 2)
        self.assertNotIn('_filtered_cache', self.image.__dict__)
