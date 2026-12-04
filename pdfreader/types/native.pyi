from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple, Type, TypeVar

_S = TypeVar("_S", bound="Stream")

null: None
Boolean = bool
Integer = int
Real = Decimal
Array = List[Any]
Dictionary = Dict[Any, Any]


class String(bytes): ...


class Name(str): ...


class HexString(str):
    @property
    def as_int(self) -> int: ...

    def to_string(self) -> str: ...

    def to_bytes(self) -> bytes: ...


def apply_filter_multi(filters: Any, binary: bytes, params: Any) -> bytes: ...


class Stream:
    dictionary: Dictionary
    stream: bytes
    declared_length: Any

    def __init__(
        self,
        info_dict: Dictionary,
        binary_stream: bytes,
        declared_length: Any = ...,
    ) -> None: ...

    @property
    def length(self) -> int: ...

    def __getitem__(self, item: Any) -> Any: ...

    def get(self, item: Any, default: Any = ...) -> Any: ...

    def __len__(self) -> int: ...

    def type(self) -> Any: ...

    @property
    def filtered(self) -> bytes: ...

    def __eq__(self, other: object) -> bool: ...

    @classmethod
    def from_stream(cls: Type[_S], other: Stream) -> _S: ...

    def __getattr__(self, item: str) -> Any: ...


class Comment(str): ...


class IndirectReference:
    num: int
    gen: int

    def __init__(self, number: int, generation: int) -> None: ...

    def __eq__(self, other: object) -> bool: ...


class IndirectObject:
    num: int
    gen: int
    val: Any

    def __init__(self, number: int, generation: int, value: Any) -> None: ...

    @property
    def id(self) -> Tuple[int, int]: ...

    def __eq__(self, other: object) -> bool: ...


PDF_TYPES: Tuple[type, ...]
ATOMIC_TYPES: Tuple[type, ...]


def is_atomic(obj: Any) -> bool: ...


class Token(str): ...
