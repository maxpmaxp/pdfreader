from typing import Any, Dict, List, Optional


class SimpleCanvas:
    images: Dict[str, Any]
    forms: Dict[str, "SimpleCanvas"]
    text_content: str
    strings: List[str]
    grouped_strings: List[str]
    annotations: Optional[Any]
    inline_images: List[Any]

    def __init__(self) -> None: ...

    def append_text(self, text: str) -> None: ...

    def reset(self) -> None: ...

    @classmethod
    def fromCanvas(cls, other: "SimpleCanvas") -> "SimpleCanvas": ...

    def copy(self) -> "SimpleCanvas": ...
