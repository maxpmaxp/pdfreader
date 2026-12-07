"""Per-document safety limits and structured recovery diagnostics."""


def _validate(name, value, allow_none):
    if value is None and allow_none:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError(
            "{} must be a positive integer{}".format(
                name, " or None" if allow_none else ""
            )
        )
    return value


class SafetyLimits(object):
    """Limits that bound the work the parser does on one hostile or damaged file.

    Pass an instance as ``limits=`` to :class:`~pdfreader.PDFDocument`,
    :class:`~pdfreader.SimplePDFViewer` or any other class that opens a document.
    The defaults are generous: real documents stay far below them. A limit that
    is reached raises :class:`~pdfreader.exceptions.ParserLimitError`.
    ``None``, where it is accepted, removes the limit.

    :param max_objects: Most indirect objects the recovery scan and the
        brute-force object lookup may register for one document (default
        5,000,000).
    :param max_xref_sections: Longest chain of cross-reference sections (the
        ``/Prev`` links of incremental updates) that is followed (default
        10,000).
    :param max_nesting_depth: Deepest nesting of arrays, dictionaries and
        literal-string parentheses in the document's objects (default 100).
        It is not optional: it protects the interpreter stack.
    :param recovery_work_factor: Work the recovery scan may spend searching for
        the end of damaged streams, as a multiple of the file size plus 1 MiB
        (default 4). Once spent, the remaining damaged streams are cut short
        instead of searched. It is not optional: without it the scan is
        quadratic.

    >>> SafetyLimits(max_objects=1000).max_objects
    1000
    >>> SafetyLimits(max_objects=0)
    Traceback (most recent call last):
    ...
    ValueError: max_objects must be a positive integer or None
    """

    names = (
        "max_objects",
        "max_xref_sections",
        "max_nesting_depth",
        "recovery_work_factor",
    )

    def __init__(
        self,
        max_objects=5000000,
        max_xref_sections=10000,
        max_nesting_depth=100,
        recovery_work_factor=4,
    ):
        self.max_objects = _validate("max_objects", max_objects, True)
        self.max_xref_sections = _validate(
            "max_xref_sections", max_xref_sections, True
        )
        self.max_nesting_depth = _validate(
            "max_nesting_depth", max_nesting_depth, False
        )
        self.recovery_work_factor = _validate(
            "recovery_work_factor", recovery_work_factor, False
        )

    def __repr__(self):
        return "SafetyLimits({})".format(", ".join(
            "{}={!r}".format(name, getattr(self, name)) for name in self.names
        ))

    def __eq__(self, other):
        if not isinstance(other, SafetyLimits):
            return NotImplemented
        return all(
            getattr(self, name) == getattr(other, name) for name in self.names
        )

    def __ne__(self, other):
        result = self.__eq__(other)
        return result if result is NotImplemented else not result

    __hash__ = None


def normalize_safety_limits(limits):
    if limits is None:
        return SafetyLimits()
    if not isinstance(limits, SafetyLimits):
        raise TypeError("limits must be a SafetyLimits instance or None")
    return limits


class RecoveryEvent(object):
    """One repair the parser made to read a damaged file.

    :ivar kind: ``"xref_rebuilt"`` (the cross-reference data was rebuilt by
        scanning the file), ``"object_scan"`` (an object missing from the
        cross-reference data was found by scanning), ``"object_missing"`` (an
        object could not be found and reads as null) or
        ``"recovery_work_exhausted"`` (the recovery work limit was spent).
    :ivar reason: short description of the damage, without file content.
    :ivar offset: byte offset the repair is about, or ``None``.
    :ivar object_ref: ``(number, generation)`` the repair is about, or ``None``.
    :ivar objects: number of objects found by the repair.
    :ivar bytes_scanned: bytes examined by the repair, when known.
    """

    __slots__ = (
        "kind", "reason", "offset", "object_ref", "objects", "bytes_scanned",
    )

    def __init__(self, kind, reason=None, offset=None, object_ref=None,
                 objects=0, bytes_scanned=0):
        self.kind = kind
        self.reason = reason
        self.offset = offset
        self.object_ref = object_ref
        self.objects = objects
        self.bytes_scanned = bytes_scanned

    def as_dict(self):
        """The event as a plain dictionary of JSON-compatible values."""
        return {
            "kind": self.kind,
            "reason": self.reason,
            "offset": self.offset,
            "object_ref": list(self.object_ref) if self.object_ref else None,
            "objects": self.objects,
            "bytes_scanned": self.bytes_scanned,
        }

    def __repr__(self):
        return "RecoveryEvent({})".format(", ".join(
            "{}={!r}".format(name, getattr(self, name)) for name in self.__slots__
            if getattr(self, name) not in (None, 0)
        ))


class RecoveryReport(object):
    """What the parser repaired to open one document (``PDFDocument.recovery``).

    A clean file has an empty report: ``bool(report)`` is false and ``events``
    is empty. Repairs are also logged; this object keeps them as data. At most
    :attr:`MAX_EVENTS` events are kept; ``dropped`` counts the later ones.

    :ivar events: list of :class:`RecoveryEvent`, oldest first.
    :ivar dropped: number of events not kept because of the cap.
    :ivar objects_scanned: objects found by recovery and brute-force scans.
    :ivar bytes_scanned: bytes examined by recovery scans.
    """

    #: most events kept per document
    MAX_EVENTS = 100

    def __init__(self):
        self.events = []
        self.dropped = 0
        self.objects_scanned = 0
        self.bytes_scanned = 0
        self._scan_event = None
        self._rebuilt = False

    def record(self, kind, **fields):
        self.objects_scanned += fields.get("objects", 0)
        self.bytes_scanned += fields.get("bytes_scanned", 0)
        if kind == "xref_rebuilt":
            self._rebuilt = True  # kept even when the event itself is dropped by the cap
        if len(self.events) < self.MAX_EVENTS:
            self.events.append(RecoveryEvent(kind, **fields))
        else:
            self.dropped += 1

    def scanned(self, objects, offset=None, object_ref=None):
        """Count objects found by the brute-force lookup in one ``object_scan`` event."""
        self.objects_scanned += objects
        event = self._scan_event
        if event is None:
            if len(self.events) >= self.MAX_EVENTS:
                self.dropped += 1
                return
            event = self._scan_event = RecoveryEvent(
                "object_scan",
                reason="object missing from the cross-reference data",
                offset=offset, object_ref=object_ref,
            )
            self.events.append(event)
        event.objects += objects

    @property
    def recovered(self):
        """True when the cross-reference data had to be rebuilt."""
        return self._rebuilt

    def __bool__(self):
        return bool(self.events or self.dropped)

    __nonzero__ = __bool__

    def __len__(self):
        return len(self.events)

    def __iter__(self):
        return iter(self.events)

    def as_dict(self):
        """The report as a plain dictionary of JSON-compatible values."""
        return {
            "recovered": self.recovered,
            "objects_scanned": self.objects_scanned,
            "bytes_scanned": self.bytes_scanned,
            "dropped": self.dropped,
            "events": [event.as_dict() for event in self.events],
        }

    def __repr__(self):
        return "<RecoveryReport: {} events, {} objects scanned>".format(
            len(self.events) + self.dropped, self.objects_scanned
        )
