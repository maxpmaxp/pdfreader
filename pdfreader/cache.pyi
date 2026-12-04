from typing import Any, Dict, Iterator, Mapping, MutableMapping, Optional, Tuple, TypeVar

_K = TypeVar("_K")
_V = TypeVar("_V")


class CacheLimits:
    names: Tuple[str, ...]
    resolved_objects: Optional[int]
    registry_objects: Optional[int]
    decoders: Optional[int]
    cmaps: Optional[int]
    pages: Optional[int]
    canvases: Optional[int]

    def __init__(
        self,
        resolved_objects: Optional[int] = ...,
        registry_objects: Optional[int] = ...,
        decoders: Optional[int] = ...,
        cmaps: Optional[int] = ...,
        pages: Optional[int] = ...,
        canvases: Optional[int] = ...,
    ) -> None: ...

    def __repr__(self) -> str: ...


def normalize_cache_limits(limits: Optional[CacheLimits]) -> CacheLimits: ...


def create_cache(max_size: Optional[int]) -> MutableMapping[Any, Any]: ...


def mapping_cache_statistics(
    mapping: Mapping[Any, Any],
) -> Dict[str, Optional[int]]: ...


class LRUCache(MutableMapping[_K, _V]):
    max_size: Optional[int]

    def __init__(self, max_size: Optional[int] = ...) -> None: ...

    def __getitem__(self, key: _K) -> _V: ...

    def __setitem__(self, key: _K, value: _V) -> None: ...

    def __delitem__(self, key: _K) -> None: ...

    def __iter__(self) -> Iterator[_K]: ...

    def __len__(self) -> int: ...

    def __contains__(self, key: object) -> bool: ...

    def clear(self) -> None: ...

    def reset_statistics(self) -> None: ...

    @property
    def statistics(self) -> Dict[str, Optional[int]]: ...
