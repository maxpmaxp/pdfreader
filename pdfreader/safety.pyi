from typing import Any, Dict, Iterator, List, Optional, Tuple


class SafetyLimits:
    names: Tuple[str, ...]
    max_objects: Optional[int]
    max_xref_sections: Optional[int]
    max_nesting_depth: int
    recovery_work_factor: int

    def __init__(
        self,
        max_objects: Optional[int] = ...,
        max_xref_sections: Optional[int] = ...,
        max_nesting_depth: int = ...,
        recovery_work_factor: int = ...,
    ) -> None: ...

    def __eq__(self, other: object) -> bool: ...


def normalize_safety_limits(limits: Optional[SafetyLimits]) -> SafetyLimits: ...


class RecoveryEvent:
    __slots__ = ("kind", "reason", "offset", "object_ref", "objects", "bytes_scanned")
    kind: str
    reason: Optional[str]
    offset: Optional[int]
    object_ref: Optional[Tuple[int, int]]
    objects: int
    bytes_scanned: int

    def __init__(
        self,
        kind: str,
        reason: Optional[str] = ...,
        offset: Optional[int] = ...,
        object_ref: Optional[Tuple[int, int]] = ...,
        objects: int = ...,
        bytes_scanned: int = ...,
    ) -> None: ...

    def as_dict(self) -> Dict[str, Any]: ...


class RecoveryReport:
    MAX_EVENTS: int
    events: List[RecoveryEvent]
    dropped: int
    objects_scanned: int
    bytes_scanned: int

    def __init__(self) -> None: ...

    def record(self, kind: str, **fields: Any) -> None: ...

    def scanned(
        self,
        objects: int,
        offset: Optional[int] = ...,
        object_ref: Optional[Tuple[int, int]] = ...,
    ) -> None: ...

    @property
    def recovered(self) -> bool: ...

    def __bool__(self) -> bool: ...

    def __len__(self) -> int: ...

    def __iter__(self) -> Iterator[RecoveryEvent]: ...

    def as_dict(self) -> Dict[str, Any]: ...
