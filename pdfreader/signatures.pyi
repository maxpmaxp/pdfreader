from datetime import datetime
from typing import Optional, Tuple


class Signature:
    @property
    def field_name(self) -> Optional[str]: ...

    @property
    def filter(self) -> Optional[str]: ...

    @property
    def sub_filter(self) -> Optional[str]: ...

    @property
    def byte_range(self) -> Tuple[int, ...]: ...

    @property
    def contents(self) -> Optional[bytes]: ...

    @property
    def signing_time(self) -> Optional[datetime]: ...

    @property
    def signing_time_raw(self) -> Optional[str]: ...

    @property
    def name(self) -> Optional[str]: ...

    @property
    def reason(self) -> Optional[str]: ...

    @property
    def location(self) -> Optional[str]: ...

    @property
    def contact_info(self) -> Optional[str]: ...

    @property
    def is_doc_timestamp(self) -> bool: ...

    @property
    def certificates(self) -> Tuple[bytes, ...]: ...

    @property
    def byte_range_valid(self) -> bool: ...

    @property
    def signed_length(self) -> Optional[int]: ...

    @property
    def trailing_bytes(self) -> Optional[int]: ...

    @property
    def covers_whole_file(self) -> bool: ...

    def __init__(
        self,
        field_name: Optional[str] = ...,
        filter: Optional[str] = ...,
        sub_filter: Optional[str] = ...,
        byte_range: Tuple[int, ...] = ...,
        contents: Optional[bytes] = ...,
        signing_time: Optional[datetime] = ...,
        signing_time_raw: Optional[str] = ...,
        name: Optional[str] = ...,
        reason: Optional[str] = ...,
        location: Optional[str] = ...,
        contact_info: Optional[str] = ...,
        is_doc_timestamp: bool = ...,
        certificates: Tuple[bytes, ...] = ...,
        byte_range_valid: bool = ...,
        signed_length: Optional[int] = ...,
        trailing_bytes: Optional[int] = ...,
        covers_whole_file: bool = ...,
    ) -> None: ...

    @property
    def has_certificate(self) -> bool: ...
