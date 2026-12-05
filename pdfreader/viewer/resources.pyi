from typing import Any, Dict, List, Optional, Set


class Resources:
    ExtGState: Dict[Any, Any]
    ColorSpace: Dict[Any, Any]
    Pattern: Dict[Any, Any]
    Shading: Dict[Any, Any]
    XObject: Dict[Any, Any]
    Font: Dict[Any, Any]
    ProcSet: Set[Any]
    Properties: Dict[Any, Any]

    def __init__(self, **kwargs: Any) -> None: ...

    def font_reference(self, name: Any) -> Any: ...

    def xobject_reference(self, name: Any) -> Any: ...

    @classmethod
    def from_page(
        cls,
        page: Any,
        resources_stack: Optional[List[Any]] = ...,
        intent: Optional[Any] = ...,
        lazy: bool = ...,
    ) -> "Resources": ...
