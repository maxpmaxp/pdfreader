from os import PathLike
from typing import Any, BinaryIO, Dict, Optional, Union

from ..cache import CacheLimits
from ..document import PDFDocument
from ..exceptions import NavigationException
from ..index import PersistentIndex
from .canvas import SimpleCanvas


class PageDoesNotExist(NavigationException, ValueError):
    def __init__(self, page: Optional[int] = ...) -> None: ...


class CanvasIterator:
    viewer: "PDFViewer"
    last_page_reached: bool

    def __init__(self, viewer: "PDFViewer") -> None: ...

    def __iter__(self) -> "CanvasIterator": ...

    def __next__(self) -> SimpleCanvas: ...


class PagesIterator:
    viewer: "PDFViewer"
    last_page_reached: bool

    def __init__(self, viewer: "PDFViewer") -> None: ...

    def __iter__(self) -> "PagesIterator": ...

    def __next__(self) -> Any: ...


class ContextualViewer:
    parser_class: Any
    operator_flow: tuple
    canvas_class: Any
    graphics_state_stack_class: Any
    operators_aliases: Dict[str, str]
    canvas: Any
    gss: Any
    resources: Any
    stream: Any
    extraction_intent: Any

    def __init__(
        self,
        stream: Any,
        resources: Any,
        gss: Any,
        extraction_intent: Optional[Any] = ...,
    ) -> None: ...

    def get_handler_name(self, obj: Any, stage: str) -> str: ...

    def get_resources(self) -> Any: ...

    def notify(self, obj: Any) -> None: ...

    def render(self) -> None: ...

    def on_document_load(self) -> None: ...

    def before_handler(self, obj: Any) -> None: ...

    def after_handler(self, obj: Any) -> None: ...


class PDFViewer(ContextualViewer):
    cache_limits: CacheLimits
    doc: PDFDocument
    current_page_number: Optional[int]

    def __init__(
        self,
        fobj: Union[BinaryIO, str, PathLike],
        password: str = ...,
        cache_limits: Optional[CacheLimits] = ...,
        index: Optional[PersistentIndex] = ...,
        use_mmap: bool = ...,
    ) -> None: ...

    def close(self) -> None: ...

    @property
    def closed(self) -> bool: ...

    def __enter__(self) -> "PDFViewer": ...

    def __exit__(self, type: Any, value: Any, traceback: Any) -> None: ...

    @property
    def metadata(self) -> Optional[Dict[Any, Any]]: ...

    @property
    def current_page(self) -> Any: ...

    @property
    def cache_statistics(self) -> Dict[str, Any]: ...

    def clear_caches(self) -> None: ...

    def navigate(self, n: int) -> None: ...

    def next(self) -> None: ...

    def __iter__(self) -> CanvasIterator: ...

    def iter_pages(self) -> PagesIterator: ...

    def prev(self) -> None: ...

    def before_navigate(self, n: int) -> None: ...

    def after_navigate(self, n: int) -> None: ...

    @property
    def annotations(self) -> Optional[Any]: ...
