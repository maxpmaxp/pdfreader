from datetime import datetime
from typing import Optional, Tuple


class Signature:
    field_name: Optional[str]
    filter: Optional[str]
    sub_filter: Optional[str]
    byte_range: Tuple[int, ...]
    contents: Optional[bytes]
    signing_time: Optional[datetime]
    signing_time_raw: Optional[str]
    name: Optional[str]
    reason: Optional[str]
    location: Optional[str]
    contact_info: Optional[str]
    is_doc_timestamp: bool
    certificates: Tuple[bytes, ...]
    byte_range_valid: bool
    signed_length: Optional[int]
    trailing_bytes: Optional[int]
    covers_whole_file: bool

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
