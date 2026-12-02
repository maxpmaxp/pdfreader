from typing import Any, List, Optional


class GraphicsState:
    CTM: Any
    LW: Any
    LC: Any
    LJ: Any
    ML: Any
    D: Any
    RI: Any
    I: Any
    Font: Any
    Tc: Any
    Tw: Any
    Tz: Any
    TL: Any
    Tr: Any
    Ts: Any
    _fields: tuple

    def __init__(self, **kwargs: Any) -> None: ...

    @property
    def font_name(self) -> Optional[Any]: ...

    def update(self, other: "GraphicsState") -> None: ...


class GraphicsStateStack(List[GraphicsState]):
    def save_state(self) -> None: ...

    def restore_state(self) -> None: ...

    @property
    def state(self) -> GraphicsState: ...

    @state.setter
    def state(self, value: GraphicsState) -> None: ...
