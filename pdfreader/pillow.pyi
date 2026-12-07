from typing import Any, List

from PIL.Image import Image as PILImage


class PILImageMixin:
    @property
    def decoded(self) -> List[Any]: ...

    @staticmethod
    def get_pil_colorspace(pdf_cs: Any) -> str: ...

    def to_Pillow(self, resources: Any = ..., apply_mask: bool = ...) -> PILImage: ...
