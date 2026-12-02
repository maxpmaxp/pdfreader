from typing import Any, BinaryIO, Dict, Iterator, Optional

from .cache import CacheLimits
from .index import PersistentIndex


class PDFDocument:
    header: Any
    trailer: Any
    root: Any
    cache_limits: CacheLimits
    parser: Any

    def __init__(
        self,
        fobj: BinaryIO,
        password: str = ...,
        cache_limits: Optional[CacheLimits] = ...,
        index: Optional[PersistentIndex] = ...,
    ) -> None: ...

    def __enter__(self) -> "PDFDocument": ...

    def __exit__(self, type: Any, value: Any, traceback: Any) -> None: ...

    def save_index(self, index: Optional[PersistentIndex] = ...) -> None: ...

    @property
    def encrypt(self) -> Optional[Any]: ...

    def build(
        self,
        obj: Any,
        visited: Optional[list] = ...,
        lazy: bool = ...,
    ) -> Any: ...

    def locate_object(self, num: int, gen: int) -> Any: ...

    def obj_by_ref(self, objref: Any) -> Any: ...

    @property
    def cache_statistics(self) -> Dict[str, Any]: ...

    def clear_caches(self) -> None: ...

    def locate_encrypt_by_ref(self, objref: Any) -> Any: ...

    def deep_obj_by_ref(self, obj: Any, maxdepth: int = ...) -> Any: ...

    def pages(self) -> Iterator[Any]: ...

    def page(self, number: int) -> Any: ...

    def invalidate_page_tree(self) -> None: ...

    @property
    def page_tree_statistics(self) -> Dict[str, Any]: ...

    @property
    def metadata(self) -> Optional[Dict[Any, Any]]: ...
