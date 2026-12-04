"""Structured information about glyph codes that could not be mapped."""

from collections import namedtuple, OrderedDict
from hashlib import sha256

from ..exceptions import ExtractionException
from ..types.native import IndirectReference, Stream


UNKNOWN_GLYPH_POLICIES = (
    "legacy", "diagnose", "replace", "escape", "raise",
)


_GlyphInfo = namedtuple(
    "_GlyphInfo",
    (
        "font_key", "raw_code", "font_name", "font_subtype",
        "font_encoding", "resource_name", "page_number", "cid", "gid",
    ),
)


class GlyphInfo(_GlyphInfo):
    """Describe one unresolved font code encountered while rendering text.

    ``font_key`` is an opaque, document-local identifier. ``raw_code`` keeps
    the original bytes selected by the font CMap's code-space boundaries.
    ``cid`` and ``gid`` are ``None`` unless the PDF provides a reliable value.
    """

    __slots__ = ()

    def __new__(
        cls,
        font_key,
        raw_code,
        font_name=None,
        font_subtype=None,
        font_encoding=None,
        resource_name=None,
        page_number=None,
        cid=None,
        gid=None,
    ):
        if not isinstance(raw_code, bytes):
            raise TypeError("raw_code must be bytes")
        return super(GlyphInfo, cls).__new__(
            cls,
            font_key,
            raw_code,
            font_name,
            font_subtype,
            font_encoding,
            resource_name,
            page_number,
            cid,
            gid,
        )

    @property
    def code_hex(self):
        """Return the unresolved source code as uppercase hexadecimal."""
        return self.raw_code.hex().upper()

    def __repr__(self):
        return (
            "GlyphInfo(font_key={!r}, code_hex={!r}, resource_name={!r}, "
            "page_number={!r})"
        ).format(
            self.font_key,
            self.code_hex,
            self.resource_name,
            self.page_number,
        )

_GlyphDiagnostic = namedtuple(
    "_GlyphDiagnostic",
    (
        "font_key", "raw_code", "font_name", "font_subtype",
        "font_encoding", "cid", "gid", "count", "resource_names",
        "page_numbers", "contexts_truncated",
    ),
)


class GlyphDiagnostic(_GlyphDiagnostic):
    """A deduplicated unresolved glyph code with occurrence context."""

    __slots__ = ()

    def __new__(
        cls,
        info,
        count,
        resource_names,
        page_numbers,
        contexts_truncated=False,
    ):
        return super(GlyphDiagnostic, cls).__new__(
            cls,
            info.font_key,
            info.raw_code,
            info.font_name,
            info.font_subtype,
            info.font_encoding,
            info.cid,
            info.gid,
            count,
            tuple(resource_names),
            tuple(page_numbers),
            contexts_truncated,
        )

    @property
    def code_hex(self):
        """Return the unresolved source code as uppercase hexadecimal."""
        return self.raw_code.hex().upper()

    def __repr__(self):
        return (
            "GlyphDiagnostic(font_key={!r}, code_hex={!r}, count={!r})"
        ).format(self.font_key, self.code_hex, self.count)


class UnknownGlyphError(ExtractionException, UnicodeError):
    """Raised when the ``raise`` unknown-glyph policy encounters a code.

    The structured :attr:`glyph` record identifies the font and preserves the
    original source bytes without guessing a Unicode value.
    """

    def __init__(self, glyph, operator=None):
        self.glyph = glyph
        super(UnknownGlyphError, self).__init__(
            "Unresolved glyph {} in font {}".format(
                glyph.code_hex,
                glyph.font_key,
            ),
            page=glyph.page_number,
            operator=operator,
            resource=glyph.resource_name,
            recovery_action="provide a glyph resolver or choose a replacement policy",
        )


def normalize_unknown_glyph_policy(policy):
    """Validate and normalize an unknown-glyph output policy."""
    if policy is None:
        policy = "legacy"
    if policy not in UNKNOWN_GLYPH_POLICIES:
        raise ValueError(
            "unknown_glyph_policy must be one of: {}".format(
                ", ".join(UNKNOWN_GLYPH_POLICIES)
            )
        )
    return policy


def escaped_glyph_code(raw_code):
    """Return an ASCII escape for unresolved source-code bytes.

    >>> escaped_glyph_code(b"\\x02")
    '\\\\x02'
    >>> escaped_glyph_code(b"\\x80\\x05")
    '\\\\x80\\\\x05'
    """
    return "".join(
        "\\x{:02X}".format(value) for value in bytearray(raw_code)
    )


class _DiagnosticEntry(object):
    __slots__ = (
        "info", "count", "resource_names", "page_numbers",
        "contexts_truncated",
    )

    def __init__(self, info):
        self.info = info
        self.count = 0
        self.resource_names = OrderedDict()
        self.page_numbers = OrderedDict()
        self.contexts_truncated = False


class GlyphDiagnostics(object):
    """Document-local, bounded context for unresolved glyph diagnostics.

    The collection is disabled by default. Repeated occurrences of the same
    font code increment a counter rather than appending another record.

    ``max_entries`` optionally caps the number of distinct entries (default
    ``None``: unlimited). Once the cap is reached, occurrences of codes that
    are not already recorded are not stored; they are counted in
    :attr:`overflow` instead. Entries already recorded keep counting.

    The object is not thread-safe: use one viewer (and one diagnostics
    object) per thread.
    """

    def __init__(self, enabled=False, context_limit=16, max_entries=None):
        if context_limit < 0:
            raise ValueError("context_limit must be non-negative")
        if max_entries is not None and max_entries < 0:
            raise ValueError("max_entries must be non-negative or None")
        self.enabled = bool(enabled)
        self.context_limit = context_limit
        self.max_entries = max_entries
        self.overflow = 0
        self._entries = OrderedDict()

    def __len__(self):
        return len(self._entries)

    def __iter__(self):
        for entry in self._entries.values():
            yield GlyphDiagnostic(
                entry.info,
                entry.count,
                entry.resource_names,
                entry.page_numbers,
                entry.contexts_truncated,
            )

    def __bool__(self):
        return bool(self._entries)

    __nonzero__ = __bool__

    def clear(self):
        """Discard collected records without disabling collection."""
        self._entries.clear()
        self.overflow = 0

    def record(self, info):
        """Record an occurrence and return its aggregate diagnostic.

        Returns ``None`` when collection is disabled or when the occurrence
        was dropped because ``max_entries`` distinct entries already exist.
        """
        if not self.enabled:
            return None
        key = (info.font_key, info.raw_code, info.cid, info.gid)
        entry = self._entries.get(key)
        if entry is None:
            if self.max_entries is not None \
                    and len(self._entries) >= self.max_entries:
                self.overflow += 1
                return None
            entry = _DiagnosticEntry(info)
            self._entries[key] = entry
        entry.count += 1
        self._remember_context(entry, entry.resource_names, info.resource_name)
        self._remember_context(entry, entry.page_numbers, info.page_number)
        return GlyphDiagnostic(
            entry.info,
            entry.count,
            entry.resource_names,
            entry.page_numbers,
            entry.contexts_truncated,
        )

    def _remember_context(self, entry, values, value):
        if value is None or value in values:
            return
        if len(values) < self.context_limit:
            values[value] = None
        else:
            entry.contexts_truncated = True


def font_key(font, reference=None):
    """Return a stable document-local key for a resolved font object."""
    if isinstance(reference, IndirectReference):
        return "object:{}:{}".format(reference.num, reference.gen)
    canonical = _canonical_object(font, set())
    digest = sha256(repr(canonical).encode("utf-8")).hexdigest()
    return "direct:{}".format(digest)


def font_metadata(font):
    """Return safe display metadata without inferring CID or glyph IDs."""
    return (
        _string_value(font.get("BaseFont")),
        _string_value(font.get("Subtype")),
        _string_value(font.get("Encoding")),
    )


def _string_value(value):
    return value if isinstance(value, str) else None


def _canonical_object(value, active):
    if isinstance(value, IndirectReference):
        return "reference", value.num, value.gen
    if isinstance(value, Stream):
        return (
            "stream",
            _canonical_object(value.dictionary, active),
            sha256(value.stream).hexdigest(),
        )
    if isinstance(value, dict):
        marker = id(value)
        if marker in active:
            return "cycle"
        active.add(marker)
        try:
            return (
                "dictionary",
                tuple(sorted(
                    (
                        _canonical_object(key, active),
                        _canonical_object(item, active),
                    )
                    for key, item in dict.items(value)
                )),
            )
        finally:
            active.remove(marker)
    if isinstance(value, (list, tuple)):
        marker = id(value)
        if marker in active:
            return "cycle"
        active.add(marker)
        try:
            return "array", tuple(
                _canonical_object(item, active) for item in value
            )
        finally:
            active.remove(marker)
    if isinstance(value, bytes):
        return "bytes", sha256(value).hexdigest()
    if value is None or isinstance(value, (bool, int, float, str)):
        return type(value).__name__, value
    return type(value).__name__, str(value)
