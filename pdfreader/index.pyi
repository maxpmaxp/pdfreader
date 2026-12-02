from typing import Any


class PersistentIndex:
    format_name: str
    format_version: int
    max_index_bytes: int
    max_xref_sections: int
    max_xref_entries: int
    max_page_sources: int
    path: str
    last_load_status: str

    def __init__(self, path: Any) -> None: ...
    def load(self, fileobj: Any) -> Any: ...
    def save(self, document: Any) -> None: ...
    def remove(self) -> None: ...
