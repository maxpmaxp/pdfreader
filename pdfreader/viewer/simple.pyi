from os import PathLike
from typing import Any, BinaryIO, Dict, Iterable, Optional, Union

from ..cache import CacheLimits
from ..codecs.glyphs import GlyphDiagnostics, GlyphResolver
from ..index import PersistentIndex
from ..safety import SafetyLimits
from .canvas import SimpleCanvas
from ..streaming import StreamingPageIterator
from .pdfviewer import ContextualViewer, PDFViewer

MAX_FORM_DEPTH: int
MAX_NESTED_FORMS: int


def object_to_string(obj: Any) -> str: ...


class TextOperatorsMixin:
    parser_class: Any
    canvas_class: Any
    operators_aliases: Dict[str, str]

    def __init__(self, *args: Any, **kwargs: Any) -> None: ...

    @property
    def extraction_intent(self) -> Any: ...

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

    def after_handler(self, obj: Any) -> None: ...

    def on_inline_image(self, obj: Any) -> None: ...

    def on_BT(self, op: Any) -> None: ...

    def on_ET(self, op: Any) -> None: ...

    def on_Tf(self, op: Any) -> None: ...

    def on_Tj(self, op: Any) -> None: ...

    def on_apostrophe(self, op: Any) -> None: ...

    def on_TJ(self, op: Any) -> None: ...

    def on_quotation(self, op: Any) -> None: ...

    def on_Tstar(self, op: Any) -> None: ...

    def on_DP(self, op: Any) -> None: ...

    def on_BDC(self, op: Any) -> None: ...

    def on_BMC(self, op: Any) -> None: ...

    def on_EMC(self, op: Any) -> None: ...

    def on_Do(self, op: Any) -> None: ...


class SimplePDFViewer(TextOperatorsMixin, PDFViewer):
    canvas: SimpleCanvas
    current_page_number: int

    def __init__(
        self,
        fobj: Union[BinaryIO, str, PathLike],
        password: Union[str, bytes, None] = ...,
        cache_limits: Optional[CacheLimits] = ...,
        *,
        index: Optional[PersistentIndex] = ...,
        use_mmap: bool = ...,
        limits: Optional[SafetyLimits] = ...,
        collect_glyph_diagnostics: bool = ...,
        glyph_resolver: Optional[GlyphResolver] = ...,
        unknown_glyph_policy: str = ...,
        unknown_glyph_replacement: str = ...,
    ) -> None: ...

    def __enter__(self) -> "SimplePDFViewer": ...

    def __exit__(self, type: Any, value: Any, traceback: Any) -> None: ...

    def close(self) -> None: ...

    def render(self) -> None: ...

    def after_navigate(self, n: int) -> None: ...

    def stream_pages(
        self,
        categories: Optional[Union[str, Iterable[str]]] = ...,
        start_page: int = ...,
    ) -> StreamingPageIterator: ...


class FormViewer(TextOperatorsMixin, ContextualViewer): ...
