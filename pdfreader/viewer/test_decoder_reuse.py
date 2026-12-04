import os
import unittest
from unittest.mock import patch

from ..codecs.decoder import CMapParser
from .simple import SimplePDFViewer


class ViewerDecoderReuseTests(unittest.TestCase):

    def test_pages_and_forms_share_document_decoder_cache(self):
        fixture = os.path.join(
            os.path.dirname(__file__),
            '..', '..', 'doc', 'examples', 'pdfs', 'maple-hollow-registration-packet.pdf'
        )
        original_cmap = CMapParser.cmap
        parse_count = [0]

        def counted_cmap(parser):
            parse_count[0] += 1
            return original_cmap(parser)

        with patch.object(CMapParser, 'cmap', new=counted_cmap):
            with open(fixture, 'rb') as source:
                viewer = SimplePDFViewer(source)
                cache = viewer._decoder_cache
                canvases = list(viewer)

        text_forms = [
            form for canvas in canvases for form in canvas.forms.values()
            if form.strings
        ]

        self.assertEqual(len(canvases), 8)
        # Many forms and pages draw text with the same few shared fonts.
        self.assertGreater(len(text_forms), 100)
        self.assertIs(viewer._decoder_cache, cache)
        self.assertEqual(parse_count[0], len(cache.cmaps))
        self.assertGreater(len(cache.cmaps), 0)
        self.assertLess(len(cache.cmaps), len(text_forms))


if __name__ == '__main__':
    unittest.main()
