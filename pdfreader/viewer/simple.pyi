from os import PathLike
from typing import Any, BinaryIO, Callable, Iterable, Optional, Union

from ..cache import CacheLimits
from ..codecs.glyphs import GlyphDiagnostics, GlyphInfo
from ..index import PersistentIndex
from .canvas import SimpleCanvas
from ..streaming import StreamingPageIterator
from .pdfviewer import ContextualViewer, PDFViewer


def object_to_string(obj: Any) -> str: ...


class TextOperatorsMixin:
    extraction_intent: Any

    @property
    def mode(self) -> Optional[str]: ...

    @property
    def decoder(self) -> Any: ...

    @property
    def glyph_diagnostics(self) -> GlyphDiagnostics: ...

    def decode_string(
        self,
        s: Any,
        honor_actual_text: bool = ...,
        operator: Optional[str] = ...,
    ) -> str: ...


GlyphResolver = Callable[[GlyphInfo], Optional[str]]


class SimplePDFViewer(TextOperatorsMixin, PDFViewer):
    canvas: SimpleCanvas
    current_page_number: int

    def __init__(
        self,
        fobj: Union[BinaryIO, str, PathLike],
        password: str = ...,
        cache_limits: Optional[CacheLimits] = ...,
        *,
        index: Optional[PersistentIndex] = ...,
        use_mmap: bool = ...,
        collect_glyph_diagnostics: bool = ...,
        glyph_resolver: Optional[GlyphResolver] = ...,
        unknown_glyph_policy: str = ...,
        unknown_glyph_replacement: str = ...,
    ) -> None: ...

    def __enter__(self) -> "SimplePDFViewer": ...

    def __exit__(self, type: Any, value: Any, traceback: Any) -> None: ...

    def close(self) -> None: ...

    def render(self) -> None: ...

    def stream_pages(
        self,
        categories: Optional[Union[str, Iterable[str]]] = ...,
        start_page: int = ...,
    ) -> StreamingPageIterator: ...


class FormViewer(TextOperatorsMixin, ContextualViewer): ...
