from typing import Any, Dict, Optional


class PDFHeader:
    version: str
    major: str
    minor: str
    offset: Optional[int]

    def __init__(self, version: str, offset: Optional[int] = ...) -> None: ...


class PDFTrailer:
    xrefs: Any
    params: Dict[str, Any]

    def __init__(self, xrefs: Any, **kwargs: Any) -> None: ...

    @property
    def root(self) -> Any: ...

    @property
    def encrypt(self) -> Any: ...

    @property
    def info(self) -> Any: ...

    @property
    def id(self) -> Any: ...
