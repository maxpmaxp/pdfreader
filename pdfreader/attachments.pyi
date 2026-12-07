import datetime
from typing import Any, BinaryIO, Iterable, List, NamedTuple, Optional, Tuple, Union


class AttachmentSource(NamedTuple):
    kind: str
    page_number: Optional[int]
    name: Optional[str]


class AttachmentCheck(NamedTuple):
    data: bytes
    size: int
    declared_size: Optional[int]
    size_matches: Optional[bool]
    md5: Optional[str]
    checksum_matches: Optional[bool]
    diagnostics: Tuple[str, ...]


class CollectionEntry(NamedTuple):
    key: str
    value: Union[str, int, float, datetime.datetime, Any, None]
    prefix: Optional[str]


class CollectionField(NamedTuple):
    key: str
    name: Optional[str]
    field_type: Optional[str]
    order: Optional[int]
    visible: Optional[bool]
    editable: Optional[bool]


DEFAULT_MAX_BYTES: int


class Attachment:
    def __init__(self, doc: Any = ..., stream: Any = ..., **values: Any) -> None: ...

    @property
    def name(self) -> Optional[str]: ...

    @property
    def unicode_name(self) -> Optional[str]: ...

    @property
    def file_name(self) -> Optional[str]: ...

    @property
    def dos_name(self) -> Optional[str]: ...

    @property
    def mac_name(self) -> Optional[str]: ...

    @property
    def unix_name(self) -> Optional[str]: ...

    @property
    def tree_name(self) -> Optional[str]: ...

    @property
    def description(self) -> Optional[str]: ...

    @property
    def mime_type(self) -> Optional[str]: ...

    @property
    def declared_size(self) -> Optional[int]: ...

    @property
    def created(self) -> Optional[datetime.datetime]: ...

    @property
    def modified(self) -> Optional[datetime.datetime]: ...

    @property
    def created_raw(self) -> Optional[str]: ...

    @property
    def modified_raw(self) -> Optional[str]: ...

    @property
    def checksum(self) -> Optional[bytes]: ...

    @property
    def relationship(self) -> Optional[str]: ...

    @property
    def file_system(self) -> Optional[str]: ...

    @property
    def has_embedded_data(self) -> bool: ...

    @property
    def sources(self) -> Tuple[AttachmentSource, ...]: ...

    @property
    def collection_item(self) -> Tuple[CollectionEntry, ...]: ...

    @property
    def problems(self) -> Tuple[str, ...]: ...

    def check(self, max_bytes: Optional[int] = ...) -> AttachmentCheck: ...

    def read(self, max_bytes: Optional[int] = ...) -> bytes: ...

    def open(self, max_bytes: Optional[int] = ...) -> BinaryIO: ...

    def __eq__(self, other: object) -> bool: ...

    def __hash__(self) -> int: ...


class AttachmentList(List[Attachment]):
    truncated: bool

    def __init__(self, items: Iterable[Attachment] = ..., truncated: bool = ...) -> None: ...


class Portfolio:
    def __init__(
        self,
        schema: Iterable[CollectionField] = ...,
        view: Optional[str] = ...,
        initial_document: Optional[str] = ...,
        sort: Iterable[Tuple[str, bool]] = ...,
        truncated: bool = ...,
    ) -> None: ...

    @property
    def schema(self) -> Tuple[CollectionField, ...]: ...

    @property
    def view(self) -> Optional[str]: ...

    @property
    def initial_document(self) -> Optional[str]: ...

    @property
    def sort(self) -> Tuple[Tuple[str, bool], ...]: ...

    @property
    def truncated(self) -> bool: ...

    def __eq__(self, other: object) -> bool: ...

    def __hash__(self) -> int: ...
