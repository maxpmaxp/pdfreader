from typing import Any, Dict, Iterable, Optional, Tuple, Type, TypeVar

from .native import Stream

_X = TypeVar("_X", bound="XRef")

MAX_GEN: int
TYPE_FREE: int
TYPE_IN_USE: int
TYPE_COMPRESSED: int
KNOWN_TYPES: Tuple[int, int, int]


class BaseXrefEntry:
    number: int
    generation: int
    type: Optional[int]

    def __init__(
        self,
        number: int,
        generation: int = ...,
        typ: Optional[int] = ...,
    ) -> None: ...

    @property
    def is_in_use(self) -> bool: ...

    @property
    def is_free(self) -> bool: ...

    @property
    def is_compressed(self) -> bool: ...

    @property
    def is_unknown(self) -> bool: ...


class XRefEntry(BaseXrefEntry):
    offset: int

    def __init__(
        self,
        offset: int,
        number: int,
        generation: int,
        typ: Optional[Any],
    ) -> None: ...


class CompressedObjEntry(BaseXrefEntry):
    index: int
    object_stream_number: int
    objstm_number: int

    def __init__(
        self,
        number: int,
        index: int,
        object_stream_number: Optional[int] = ...,
    ) -> None: ...


class XRef:
    free: Dict[int, BaseXrefEntry]
    in_use: Dict[int, BaseXrefEntry]
    compressed: Dict[int, BaseXrefEntry]
    unknown: Dict[int, BaseXrefEntry]

    def __init__(self) -> None: ...

    def __len__(self) -> int: ...

    def add_entry(self, entry: BaseXrefEntry) -> None: ...

    def add_parsed_entry(
        self, number: int, offset: int, generation: int, typ: Any
    ) -> None: ...

    def merge(self, other: XRef) -> None: ...

    @classmethod
    def build_lookup(cls, xrefs: Iterable[XRef]) -> Dict[int, BaseXrefEntry]: ...

    @classmethod
    def from_stream(cls: Type[_X], stream: Stream) -> _X: ...
