from typing import Any, Dict, Iterator, List, Optional, Union

from .native import HexString

MAX_LISTED_CODES: int


class Range:
    int_begin: int
    int_end: int
    begin: str
    end: str
    size: int

    def __init__(self, begin: str, end: str) -> None: ...

    def match_size(self, item: str) -> bool: ...

    def __contains__(self, item: HexString) -> bool: ...

    def __len__(self) -> int: ...

    def __iter__(self) -> Iterator[str]: ...


class MapRange(Range):
    map_to_start: Union[int, str]

    def __init__(self, begin: str, end: str, map_to_start: Union[int, str]) -> None: ...

    def __getitem__(self, item: str) -> str: ...

    def get(self, item: str, default: Any = ...) -> Any: ...


class BFChar:
    begin: str
    mapped: str

    def __init__(self, begin: str, mapped: str) -> None: ...

    def match_size(self, item: str) -> bool: ...

    def __contains__(self, item: str) -> bool: ...

    def __len__(self) -> int: ...

    def __getitem__(self, item: str) -> str: ...

    def get(self, item: str, default: Any = ...) -> Any: ...


class CodespaceRanges:
    ranges: List[Range]

    def __init__(self) -> None: ...

    def __bool__(self) -> bool: ...

    def __contains__(self, item: str) -> bool: ...

    def add(self, robj: Range) -> None: ...

    @property
    def max(self) -> int: ...

    @property
    def as_list(self) -> List[HexString]: ...

    def __len__(self) -> int: ...

    def merge(self, other: CodespaceRanges) -> None: ...


class MappedCodespaceRanges(CodespaceRanges):
    def __init__(self) -> None: ...

    @property
    def code_lengths(self) -> List[int]: ...

    def __getitem__(self, item: str) -> str: ...

    def get(self, item: str, default: Any = ...) -> Any: ...

    @property
    def as_dict(self) -> Dict[HexString, str]: ...


class CMapResource:
    name: Any
    codespace_ranges: Optional[CodespaceRanges]
    cid_ranges: Optional[MappedCodespaceRanges]
    notdef_ranges: Optional[MappedCodespaceRanges]
    bf_ranges: Optional[MappedCodespaceRanges]

    def __init__(
        self,
        name: Any,
        codespace_ranges: Optional[CodespaceRanges] = ...,
        cid_ranges: Optional[MappedCodespaceRanges] = ...,
        notdef_ranges: Optional[MappedCodespaceRanges] = ...,
        bf_ranges: Optional[MappedCodespaceRanges] = ...,
    ) -> None: ...
