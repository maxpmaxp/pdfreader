from .cache import CacheLimits as CacheLimits
from .codecs import (
    GlyphDiagnostic as GlyphDiagnostic,
    GlyphDiagnostics as GlyphDiagnostics,
    GlyphInfo as GlyphInfo,
    UnknownGlyphError as UnknownGlyphError,
    register_pdf_encodings as register_pdf_encodings,
)
from .document import PDFDocument as PDFDocument
from .viewer import PageDoesNotExist as PageDoesNotExist
from .viewer import SimplePDFViewer as SimplePDFViewer

__version__: str
version: str
