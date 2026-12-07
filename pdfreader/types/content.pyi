from typing import Any, Dict, List, Optional

from ..pillow import PILImageMixin


class StreamContent:
    @property
    def as_source_code(self) -> str: ...


class InlineImage(PILImageMixin, StreamContent):
    dictionary: Dict[Any, Any]
    data: bytes
    resources: Any

    def __init__(self, entries: Dict[Any, Any], data: bytes) -> None: ...

    @property
    def Filter(self) -> Any: ...

    @property
    def Width(self) -> Any: ...

    @property
    def Height(self) -> Any: ...

    @property
    def ColorSpace(self) -> Any: ...

    @property
    def BitsPerComponent(self) -> Any: ...

    @property
    def Decode(self) -> Any: ...

    @property
    def DecodeParms(self) -> Any: ...

    @property
    def Intent(self) -> Any: ...

    @property
    def Interpolate(self) -> Any: ...

    @property
    def ImageMask(self) -> Any: ...

    @property
    def filtered(self) -> bytes: ...


class Operator(StreamContent):
    name: str
    args: List[Any]

    def __init__(self, name: str, args: List[Any]) -> None: ...
