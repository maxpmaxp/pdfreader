from os import PathLike
from typing import Any, BinaryIO, Dict, Iterator, List, Optional, Union

from .attachments import AttachmentList, Portfolio
from .cache import CacheLimits
from .forms import AcroForm, FormField
from .index import PersistentIndex
from .safety import RecoveryReport, SafetyLimits
from .signatures import Signature


class PDFDocument:
    header: Any
    trailer: Any
    root: Any
    cache_limits: CacheLimits
    parser: Any

    def __init__(
        self,
        fobj: Union[BinaryIO, str, PathLike],
        password: Union[str, bytes, None] = ...,
        cache_limits: Optional[CacheLimits] = ...,
        index: Optional[PersistentIndex] = ...,
        use_mmap: bool = ...,
        limits: Optional[SafetyLimits] = ...,
    ) -> None: ...

    limits: SafetyLimits

    @property
    def recovery(self) -> RecoveryReport: ...

    def __enter__(self) -> "PDFDocument": ...

    def __exit__(self, type: Any, value: Any, traceback: Any) -> None: ...

    def save_index(self, index: Optional[PersistentIndex] = ...) -> None: ...

    @property
    def closed(self) -> bool: ...

    def close(self) -> None: ...

    @property
    def encrypt(self) -> Optional[Any]: ...

    max_build_depth: int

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

    @property
    def signatures(self) -> List[Signature]: ...

    @property
    def form(self) -> Optional[AcroForm]: ...

    @property
    def form_fields(self) -> List[FormField]: ...

    @property
    def attachments(self) -> AttachmentList: ...

    @property
    def portfolio(self) -> Optional[Portfolio]: ...
