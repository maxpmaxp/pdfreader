from typing import Iterator, NamedTuple, Optional, Tuple, TypeVar, Union, overload

_T = TypeVar("_T")


class FormOption(NamedTuple):
    value: str
    label: str


class FormWidget(NamedTuple):
    page_number: Optional[int]
    rect: Optional[Tuple[float, float, float, float]]
    appearance_state: Optional[str]
    on_state: Optional[str]
    appearance_states: Tuple[str, ...]


class FormField:
    @property
    def name(self) -> Optional[str]: ...

    @property
    def partial_name(self) -> Optional[str]: ...

    @property
    def field_type(self) -> str: ...

    @property
    def pdf_type(self) -> Optional[str]: ...

    @property
    def value(self) -> Union[str, Tuple[str, ...], None]: ...

    @property
    def default_value(self) -> Union[str, Tuple[str, ...], None]: ...

    @property
    def checked(self) -> Optional[bool]: ...

    @property
    def selected_values(self) -> Tuple[str, ...]: ...

    @property
    def flags(self) -> int: ...

    @property
    def options(self) -> Tuple[FormOption, ...]: ...

    @property
    def max_length(self) -> Optional[int]: ...

    @property
    def alternate_name(self) -> Optional[str]: ...

    @property
    def mapping_name(self) -> Optional[str]: ...

    @property
    def default_appearance(self) -> Optional[str]: ...

    @property
    def quadding(self) -> Optional[int]: ...

    @property
    def export_values(self) -> Tuple[str, ...]: ...

    @property
    def widgets(self) -> Tuple[FormWidget, ...]: ...

    @property
    def read_only(self) -> bool: ...

    @property
    def required(self) -> bool: ...

    @property
    def no_export(self) -> bool: ...

    @property
    def multiline(self) -> bool: ...

    @property
    def password(self) -> bool: ...

    @property
    def no_toggle_to_off(self) -> bool: ...

    @property
    def radio(self) -> bool: ...

    @property
    def pushbutton(self) -> bool: ...

    @property
    def combo(self) -> bool: ...

    @property
    def edit(self) -> bool: ...

    @property
    def sort(self) -> bool: ...

    @property
    def file_select(self) -> bool: ...

    @property
    def multi_select(self) -> bool: ...

    @property
    def do_not_spell_check(self) -> bool: ...

    @property
    def do_not_scroll(self) -> bool: ...

    @property
    def comb(self) -> bool: ...

    @property
    def rich_text(self) -> bool: ...

    @property
    def radios_in_unison(self) -> bool: ...

    @property
    def commit_on_selection_change(self) -> bool: ...

    def __init__(
        self,
        name: Optional[str] = ...,
        partial_name: Optional[str] = ...,
        field_type: str = ...,
        pdf_type: Optional[str] = ...,
        value: Union[str, Tuple[str, ...], None] = ...,
        default_value: Union[str, Tuple[str, ...], None] = ...,
        checked: Optional[bool] = ...,
        selected_values: Tuple[str, ...] = ...,
        flags: int = ...,
        options: Tuple[FormOption, ...] = ...,
        max_length: Optional[int] = ...,
        alternate_name: Optional[str] = ...,
        mapping_name: Optional[str] = ...,
        default_appearance: Optional[str] = ...,
        quadding: Optional[int] = ...,
        export_values: Tuple[str, ...] = ...,
        widgets: Tuple[FormWidget, ...] = ...,
    ) -> None: ...


class AcroForm:
    @property
    def fields(self) -> Tuple[FormField, ...]: ...

    @property
    def need_appearances(self) -> bool: ...

    @property
    def has_xfa(self) -> bool: ...

    @property
    def signature_flags(self) -> int: ...

    @property
    def default_appearance(self) -> Optional[str]: ...

    @property
    def quadding(self) -> Optional[int]: ...

    @property
    def truncated(self) -> bool: ...

    def __init__(
        self,
        fields: Tuple[FormField, ...] = ...,
        need_appearances: bool = ...,
        has_xfa: bool = ...,
        signature_flags: int = ...,
        default_appearance: Optional[str] = ...,
        quadding: Optional[int] = ...,
        truncated: bool = ...,
    ) -> None: ...

    @overload
    def get(self, name: str) -> Optional[FormField]: ...

    @overload
    def get(self, name: str, default: _T) -> Union[FormField, _T]: ...

    def fields_on_page(self, page_number: int) -> Tuple[FormField, ...]: ...

    def __iter__(self) -> Iterator[FormField]: ...

    def __len__(self) -> int: ...
