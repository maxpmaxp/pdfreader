from typing import Any, Dict, Optional, Tuple


class PDFException(Exception):
    page: Optional[int]
    object_ref: Optional[Tuple[int, int]]
    operator: Optional[str]
    filter: Optional[str]
    resource: Optional[str]
    recovery_action: Optional[str]
    context: Dict[str, Any]

    def __init__(
        self,
        message: Optional[str] = ...,
        page: Optional[int] = ...,
        object_ref: Optional[Any] = ...,
        operator: Optional[str] = ...,
        filter: Optional[str] = ...,
        resource: Optional[str] = ...,
        recovery_action: Optional[str] = ...,
    ) -> None: ...

    def add_context(self, **values: Any) -> "PDFException": ...


class ParseException(PDFException, ValueError): ...


class ParserException(ParseException): ...


class ParserLimitError(ParserException): ...


class TokenNotFound(ParserException): ...


class EOFException(ParseException): ...


class BufferReadError(ParseException, TypeError): ...


class FilterException(PDFException, ValueError): ...


class UnsupportedFilterError(FilterException, NotImplementedError): ...


class FilterLimitError(FilterException): ...


class InvalidFilterError(FilterException, TypeError): ...


class EncryptionException(PDFException, ValueError): ...


class UnsupportedEncryptionError(EncryptionException): ...


class InvalidPasswordError(EncryptionException): ...


class InvalidEncryptionObjectError(EncryptionException, TypeError): ...


class NavigationException(PDFException): ...


class ResourceException(PDFException): ...


class ExtractionException(PDFException, ValueError): ...


class PersistentIndexError(PDFException, ValueError): ...


class IndexFormatError(PersistentIndexError): ...


class ImageConversionError(ExtractionException): ...
class AttachmentError(ExtractionException): ...
class AttachmentLimitError(AttachmentError): ...
