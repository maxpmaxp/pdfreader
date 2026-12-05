from typing import Any, Dict, Iterable, Iterator, Optional, Tuple, Union

__all__ = (
    "ExtractionCategories",
    "StreamingPage",
    "StreamingPageIterator",
)


class ExtractionCategories:
    TEXT: str
    IMAGES: str
    ANNOTATIONS: str
    FORMS: str
    DIAGNOSTICS: str
    METADATA: str
    FULL_RENDERING: str
    ALL: Tuple[str, ...]

    @classmethod
    def normalize(
        cls,
        categories: Optional[Union[str, Iterable[str]]],
    ) -> Tuple[str, ...]: ...


class StreamingPage(Dict[str, Any]):
    page_number: int
    categories: Tuple[str, ...]

    def __init__(
        self,
        page_number: int,
        categories: Iterable[str],
        values: Dict[str, Any],
    ) -> None: ...

    def as_dict(self) -> Dict[str, Any]: ...


class StreamingPageIterator(Iterator[StreamingPage]):
    viewer: Any
    categories: Tuple[str, ...]
    next_page: int
    closed: bool

    def __init__(
        self,
        viewer: Any,
        categories: Optional[Union[str, Iterable[str]]],
        start_page: int = ...,
    ) -> None: ...

    def __iter__(self) -> "StreamingPageIterator": ...

    def __next__(self) -> StreamingPage: ...

    def __enter__(self) -> "StreamingPageIterator": ...

    def __exit__(self, type: Any, value: Any, traceback: Any) -> None: ...

    def close(self) -> None: ...
    def __del__(self) -> None: ...
