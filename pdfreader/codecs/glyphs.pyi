from typing import Any, Callable, Iterable, Iterator, Optional, Tuple

from ..exceptions import ExtractionException

UNKNOWN_GLYPH_POLICIES: Tuple[str, ...]


class GlyphInfo:
    font_key: str
    raw_code: bytes
    font_name: Optional[str]
    font_subtype: Optional[str]
    font_encoding: Optional[str]
    resource_name: Optional[str]
    page_number: Optional[int]
    cid: Optional[int]
    gid: Optional[int]

    def __new__(
        cls,
        font_key: str,
        raw_code: bytes,
        font_name: Optional[str] = ...,
        font_subtype: Optional[str] = ...,
        font_encoding: Optional[str] = ...,
        resource_name: Optional[str] = ...,
        page_number: Optional[int] = ...,
        cid: Optional[int] = ...,
        gid: Optional[int] = ...,
    ) -> "GlyphInfo": ...

    @property
    def code_hex(self) -> str: ...


class GlyphDiagnostic:
    font_key: str
    raw_code: bytes
    font_name: Optional[str]
    font_subtype: Optional[str]
    font_encoding: Optional[str]
    cid: Optional[int]
    gid: Optional[int]
    count: int
    resource_names: Tuple[str, ...]
    page_numbers: Tuple[int, ...]
    contexts_truncated: bool

    def __new__(
        cls,
        info: GlyphInfo,
        count: int,
        resource_names: Iterable[str],
        page_numbers: Iterable[int],
        contexts_truncated: bool = ...,
    ) -> "GlyphDiagnostic": ...

    @property
    def code_hex(self) -> str: ...


class UnknownGlyphError(ExtractionException, UnicodeError):
    glyph: GlyphInfo

    def __init__(self, glyph: GlyphInfo, operator: Optional[str] = ...) -> None: ...


class GlyphDiagnostics:
    enabled: bool
    context_limit: int
    max_entries: Optional[int]
    overflow: int

    def __init__(
        self,
        enabled: bool = ...,
        context_limit: int = ...,
        max_entries: Optional[int] = ...,
    ) -> None: ...

    def __len__(self) -> int: ...

    def __iter__(self) -> Iterator[GlyphDiagnostic]: ...

    def __bool__(self) -> bool: ...

    def clear(self) -> None: ...

    def record(self, info: GlyphInfo) -> Optional[GlyphDiagnostic]: ...


def normalize_unknown_glyph_policy(policy: Optional[str]) -> str: ...


def escaped_glyph_code(raw_code: bytes) -> str: ...


GlyphResolver = Callable[[GlyphInfo], Optional[str]]


def font_key(font: Any, reference: Any = ...) -> str: ...


def font_metadata(font: Any) -> Tuple[Optional[str], Optional[str], Optional[str]]: ...
