from .codecs import (
    GlyphDiagnostic, GlyphDiagnostics, GlyphInfo, UnknownGlyphError,
    register_pdf_encodings,
)
from .cache import CacheLimits
from .document import PDFDocument
from .viewer import SimplePDFViewer, PageDoesNotExist

register_pdf_encodings()

#: package version
__version__ = version = '0.1.16'
