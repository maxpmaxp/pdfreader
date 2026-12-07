"""Read-only access to embedded files (attachments) and portfolio metadata.

Everything here reports what the file stores. Nothing is written to disk, no file
name is ever turned into a path, and the bytes of an attachment are decoded only
when the caller asks for them, under a size limit. The checksum and the size an
attachment declares are hints from the file, not facts: they are compared with the
decoded data and a difference is reported, never trusted.
"""
import hashlib
import io
import itertools
import logging
from collections import namedtuple
from decimal import Decimal

from .exceptions import (
    AttachmentError, AttachmentLimitError, FilterLimitError, ParserLimitError,
    PDFException,
)
from .filters import limits
from .signatures import _is_dict, _name, _raw_items, _text
from .types.native import HexString, IndirectReference, Stream, apply_filter_multi
from .utils import from_pdf_datetime

_log = logging.getLogger(__name__)

#: Largest decoded size :meth:`Attachment.read` accepts unless the caller says otherwise.
DEFAULT_MAX_BYTES = 256 * 1024 * 1024

#: Deepest nesting of the ``/EmbeddedFiles`` name tree that is followed.
_MAX_TREE_DEPTH = 64
#: Most name tree nodes visited.
_MAX_TREE_NODES = 100000
#: Most different file specifications listed.
_MAX_ATTACHMENTS = 100000
#: Most entries looked at in all sources together (name tree entries, ``/AF``
#: entries, pages and annotations; repeated and unreadable ones included).
_MAX_ENTRIES = 1000000
#: Most places remembered for one file specification.
_MAX_SOURCES = 100
#: Most schema fields and collection item entries read.
_MAX_COLLECTION_ENTRIES = 10000

#: ``/EF`` keys in the order in which the embedded file stream is looked for.
_EMBEDDED_KEYS = ("F", "UF", "DOS", "Mac", "Unix")


class AttachmentSource(namedtuple("AttachmentSource", ("kind", "page_number", "name"))):
    """One place a file specification was found.

    ``kind``
        ``"name_tree"`` (the catalog ``/Names /EmbeddedFiles`` name tree),
        ``"annotation"`` (the ``/FS`` of a file attachment annotation),
        ``"catalog_af"``, ``"page_af"`` or ``"annotation_af"`` (an ``/AF``
        associated files array of the catalog, a page or an annotation).
    ``page_number``
        One-based page number for the page and annotation kinds, else ``None``.
    ``name``
        The key of the name tree entry (``"name_tree"`` only), else ``None``.
    """

    __slots__ = ()


class AttachmentCheck(namedtuple("AttachmentCheck", (
        "data", "size", "declared_size", "size_matches", "md5", "checksum_matches",
        "diagnostics"))):
    """The decoded bytes of an attachment together with what they say about its metadata.

    ``data``
        The decoded bytes.
    ``size``
        ``len(data)``.
    ``declared_size``
        The ``/Params /Size`` of the file, or ``None``.
    ``size_matches``
        ``True`` or ``False`` when the file declared a size, else ``None``.
    ``md5``
        The lowercase hexadecimal MD5 of ``data`` (``None`` when this Python
        build has no MD5).
    ``checksum_matches``
        ``True`` or ``False`` when the file declared a usable 16 byte
        ``/CheckSum``, else ``None``.
    ``diagnostics``
        Tuple of short texts, one for each difference or unusable value found.
        Empty when everything declared agrees with the data.

    The MD5 of the file format is an integrity hint written by the producer. Anyone
    who can change the file can change the checksum too: it is no protection against
    tampering.
    """

    __slots__ = ()


class CollectionEntry(namedtuple("CollectionEntry", ("key", "value", "prefix"))):
    """One value of the portfolio metadata (``/CI``) of an attachment.

    ``key`` is the schema field key, ``value`` a ``str``, a number, a
    ``datetime`` (when the schema field is a date) or ``None``, and ``prefix``
    the optional text shown before it (``None`` when there is none).
    """

    __slots__ = ()


class CollectionField(namedtuple("CollectionField", (
        "key", "name", "field_type", "order", "visible", "editable"))):
    """One field of a portfolio schema (``/Collection /Schema``).

    ``key`` is the key the per-file ``/CI`` entries use, ``name`` the text shown
    as the column title, ``field_type`` the ``/Subtype`` name (``S`` text, ``D``
    date, ``N`` number, ``F`` file name, ``Desc``, ``ModDate``, ``CreationDate``,
    ``Size`` or ``CompressedSize``), ``order`` the ``/O`` integer, ``visible`` and
    ``editable`` the ``/V`` and ``/E`` booleans (``None`` when missing).
    """

    __slots__ = ()


class _ReadOnly(object):
    """Immutable, comparable and hashable value object over ``_fields``."""

    __slots__ = ()
    _fields = ()

    def __setattr__(self, name, value):
        raise AttributeError("{} is read-only".format(type(self).__name__))

    def __delattr__(self, name):
        raise AttributeError("{} is read-only".format(type(self).__name__))

    def _key(self):
        return tuple(getattr(self, slot) for slot in self._fields)

    def __eq__(self, other):
        if type(other) is not type(self):
            return NotImplemented
        return self._key() == other._key()

    def __ne__(self, other):
        result = self.__eq__(other)
        return result if result is NotImplemented else not result

    def __hash__(self):
        return hash(self._key())


class Attachment(_ReadOnly):
    """One file specification that holds, or points to, a file. Read-only.

    Get them from :attr:`pdfreader.document.PDFDocument.attachments`. All the
    values are reported as stored and nothing about them is verified, except in
    :meth:`check`. The bytes are decoded only by :meth:`read`, :meth:`open` and
    :meth:`check`; nothing is ever written to disk.

    .. attribute:: name

       The best name for the file: ``unicode_name``, else ``file_name``, else the
       platform names, else the name tree key. ``None`` when there is none.
       Names are untrusted text: they can be empty, repeated, contain directory
       parts, ``..`` or control characters, and are never joined to a path here.

    .. attribute:: unicode_name, file_name, dos_name, mac_name, unix_name, tree_name

       ``/UF`` (Unicode), ``/F`` (the file specification string), the legacy
       ``/DOS``, ``/Mac`` and ``/Unix`` names, and the key of the first name
       tree entry that refers to the file. ``None`` when missing.

    .. attribute:: description

       ``/Desc`` text, or ``None``.

    .. attribute:: mime_type

       The ``/Subtype`` of the embedded file stream (for example
       ``"application/pdf"``), or ``None``.

    .. attribute:: declared_size

       ``/Params /Size`` of the stream as stored (the size of the decoded data),
       or ``None``.

    .. attribute:: created, modified, created_raw, modified_raw

       ``/Params /CreationDate`` and ``/ModDate`` as ``datetime`` (``None`` when
       missing or not a valid PDF date) and as the stored text.

    .. attribute:: checksum

       ``/Params /CheckSum`` as stored (16 bytes, the MD5 of the decoded data),
       or ``None``.

    .. attribute:: relationship

       ``/AFRelationship`` name (``Source``, ``Data``, ``Alternative``,
       ``Supplement``, ``EncryptedPayload``, ``FormData``, ``Schema`` or
       ``Unspecified``), or ``None``.

    .. attribute:: file_system

       ``/FS`` name of the file specification (``URL`` for a web address), or
       ``None``.

    .. attribute:: has_embedded_data

       ``True`` when the file specification has an embedded file stream. When
       ``False`` the file lives outside this PDF (a path, a URL) or the stream is
       missing, and :meth:`read` raises :class:`~pdfreader.exceptions.AttachmentError`.

    .. attribute:: sources

       Tuple of :class:`AttachmentSource`: every place that refers to the file
       specification, in the order they were found.

    .. attribute:: collection_item

       Tuple of :class:`CollectionEntry`: the portfolio metadata (``/CI``) of
       the file, empty when there is none.

    .. attribute:: problems

       Tuple of short texts about unusable or inconsistent entries found while
       the file specification was read (a missing stream, an invalid date, ...).
    """

    _fields = (
        "name", "unicode_name", "file_name", "dos_name", "mac_name", "unix_name",
        "tree_name", "description", "mime_type", "declared_size", "created", "modified",
        "created_raw", "modified_raw", "checksum", "relationship", "file_system",
        "has_embedded_data", "sources", "collection_item", "problems",
    )
    __slots__ = _fields + ("_doc", "_stream")

    def __init__(self, doc=None, stream=None, **values):
        for name in self._fields:
            object.__setattr__(self, name, values.pop(name, None))
        if values:
            raise TypeError("unknown attachment field: {}".format(sorted(values)[0]))
        for name in ("sources", "collection_item", "problems"):
            object.__setattr__(self, name, tuple(getattr(self, name) or ()))
        object.__setattr__(self, "has_embedded_data", bool(self.has_embedded_data))
        object.__setattr__(self, "_doc", doc)
        object.__setattr__(self, "_stream", stream)

    def __repr__(self):
        return "Attachment(name={!r}, declared_size={!r}, has_embedded_data={!r})".format(
            self.name, self.declared_size, self.has_embedded_data)

    def check(self, max_bytes=DEFAULT_MAX_BYTES):
        """Decode the file and compare the result with its declared metadata.

        :param max_bytes: most bytes the decoded file may have, or ``None`` for
            no limit beyond ``pdfreader.filters.limits.MAX_DECODED_SIZE``. The
            limit is enforced while the Flate, LZW and run-length filters
            decode, so a compressed bomb is stopped early; the result of any
            other filter is checked after decoding. The declared size is never used to skip or shorten the work.
        :return: :class:`AttachmentCheck`
        :raises AttachmentLimitError: the decoded file is larger than ``max_bytes``.
        :raises AttachmentError: there is no embedded data, or it cannot be decoded.
        :raises NavigationException: the document is closed.
        :raises ParserLimitError: a safety limit of the document was reached.
        """
        if max_bytes is not None and (
                isinstance(max_bytes, bool) or not isinstance(max_bytes, int) or max_bytes < 0):
            raise ValueError("max_bytes must be a non-negative integer or None")
        if self._doc is not None:
            self._doc._check_open()
        stream = self._stream
        if stream is None:
            raise AttachmentError(
                "The file specification has no embedded file stream: the file is not in this PDF.",
                resource=self.name if self.name is None or len(self.name) <= 64
                else self.name[:61] + "...",
                recovery_action="check has_embedded_data before reading",
            )
        try:
            filters, params = stream._filter_entries()
            with limits.decoded_size_cap(max_bytes):
                data = apply_filter_multi(filters, stream.stream, params)
        except FilterLimitError as error:
            effective = [value for value in (max_bytes, limits.maximum()) if value is not None]
            raise AttachmentLimitError(
                "The embedded file is larger than the limit of {} bytes.".format(
                    min(effective) if effective else "the filter"),
                recovery_action="raise max_bytes or skip the file",
            ) from error
        except ParserLimitError:
            raise
        except PDFException as error:
            raise AttachmentError(
                "The embedded file stream cannot be decoded.",
                filter=getattr(error, "filter", None),
                recovery_action="skip the file",
            ) from error
        if max_bytes is not None and len(data) > max_bytes:
            raise AttachmentLimitError(
                "The embedded file is larger than the limit of {} bytes.".format(max_bytes),
                recovery_action="raise max_bytes or skip the file",
            )
        return _compare(self, data)

    def read(self, max_bytes=DEFAULT_MAX_BYTES):
        """The decoded bytes of the file, under the same limit as :meth:`check`.

        A difference between the data and the declared size or checksum is logged
        as a warning; call :meth:`check` to get it as a value.
        """
        result = self.check(max_bytes)
        for text in result.diagnostics:
            _log.warning("Attachment %r: %s", self.name, text)
        return result.data

    def open(self, max_bytes=DEFAULT_MAX_BYTES):
        """A new binary in-memory file with the decoded bytes (see :meth:`read`)."""
        return io.BytesIO(self.read(max_bytes))


class AttachmentList(list):
    """A ``list`` of :class:`Attachment`; ``truncated`` is ``True`` when a limit
    cut the search short (see :doc:`/attachments`) and files may be missing."""

    def __init__(self, items=(), truncated=False):
        super(AttachmentList, self).__init__(items)
        self.truncated = bool(truncated)


class Portfolio(_ReadOnly):
    """The portfolio (collection) view settings of a document, as stored.

    .. attribute:: schema

       Tuple of :class:`CollectionField`, in the order of the file.

    .. attribute:: view

       ``/View``: ``"D"`` (details), ``"T"`` (tiles) or ``"H"`` (hidden), or
       ``None`` when missing.

    .. attribute:: initial_document

       ``/D`` text: the name of the attachment shown first, or ``None``.

    .. attribute:: sort

       Tuple of ``(field key, ascending)`` pairs from ``/Sort``.

    .. attribute:: truncated

       ``True`` when the schema had more than 10000 fields and was cut short.

    The per-file values are in :attr:`Attachment.collection_item`.
    """

    _fields = ("schema", "view", "initial_document", "sort", "truncated")
    __slots__ = _fields

    def __init__(self, schema=(), view=None, initial_document=None, sort=(), truncated=False):
        object.__setattr__(self, "schema", tuple(schema))
        object.__setattr__(self, "view", view)
        object.__setattr__(self, "initial_document", initial_document)
        object.__setattr__(self, "sort", tuple(sort))
        object.__setattr__(self, "truncated", bool(truncated))

    def __repr__(self):
        return "Portfolio(view={!r}, fields={})".format(self.view, len(self.schema))


# -- comparison with the declared metadata ------------------------------------

def _md5(data):
    try:
        try:
            return hashlib.md5(data, usedforsecurity=False).hexdigest()
        except TypeError:  # before Python 3.9
            return hashlib.md5(data).hexdigest()
    except ValueError:  # a build without MD5 (FIPS mode)
        return None


def _compare(attachment, data):
    diagnostics = []
    size = len(data)
    declared = attachment.declared_size
    size_matches = None
    if declared is not None:
        size_matches = declared == size
        if not size_matches:
            diagnostics.append(
                "the decoded size is {} bytes but /Size declares {}".format(size, declared))
    digest = _md5(data)
    checksum_matches = None
    checksum = attachment.checksum
    if checksum is not None:
        if len(checksum) != 16:
            diagnostics.append(
                "the /CheckSum has {} bytes instead of 16, it is not compared".format(len(checksum)))
        elif digest is None:
            diagnostics.append("MD5 is not available in this Python, the /CheckSum is not compared")
        else:
            checksum_matches = bytes(checksum).hex() == digest
            if not checksum_matches:
                diagnostics.append("the MD5 of the decoded data differs from /CheckSum")
    return AttachmentCheck(data, size, declared, size_matches, digest, checksum_matches,
                           tuple(diagnostics))


# -- reading file specifications ----------------------------------------------

def _reference_of(raw):
    if isinstance(raw, IndirectReference):
        return raw
    return getattr(raw, "__dict__", {}).get("_array_source_reference")


def _identity(raw):
    reference = _reference_of(raw)
    return (reference.num, reference.gen) if reference is not None else id(raw)


def _read(doc, raw):
    """The resolved object of a raw value, or ``None`` when it cannot be read."""
    try:
        return doc.build(raw, lazy=True)
    except ParserLimitError:
        raise
    except PDFException:
        _log.warning("Cannot read an object of the attachment scan", exc_info=True)
        return None


def _get(node, key):
    """``node.get(key)``; a damaged entry reads as missing, a reached limit is raised."""
    try:
        return node.get(key)
    except ParserLimitError:
        raise
    except PDFException:
        _log.warning("Cannot read the entry /%s of an attachment object", key, exc_info=True)
        return None


def _attr(stream, key):
    """The resolved ``key`` entry of a stream object."""
    try:
        return getattr(stream, key)
    except ParserLimitError:
        raise
    except PDFException:
        _log.warning("Cannot read the entry /%s of an embedded file stream", key, exc_info=True)
        return None


def _bounded(array, count):
    """At most ``count`` unresolved items of an array object."""
    return list(itertools.islice(_raw_items(array), count))


def _int(value):
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _bytes(value):
    if isinstance(value, HexString):
        try:
            return value.to_bytes()
        except ValueError:
            return None
    if isinstance(value, bytes):
        return bytes(value)
    return None


def _date(value, label, problems):
    text = _text(value)
    if text is None:
        if value is not None:
            problems.append("/{} is not a string".format(label))
        return None, None
    try:
        return from_pdf_datetime(text), text
    except (ValueError, TypeError, OverflowError):
        problems.append("/{} is not a valid PDF date".format(label))
        return None, text


def _number(value):
    if isinstance(value, bool) or not isinstance(value, (int, float, Decimal)):
        return None
    return value


class _Scan(object):
    """Collects the file specifications of every source, each object once."""

    def __init__(self, doc):
        self.doc = doc
        self.truncated = False
        self.entries = 0
        self._records = {}
        self.records = []

    def spend(self):
        """Counts one entry; ``False`` once the budget of entries is used up."""
        self.entries += 1
        if self.entries > _MAX_ENTRIES:
            if not self.truncated:
                _log.warning("The attachment scan stopped after %d entries", _MAX_ENTRIES)
            self.truncated = True
            return False
        return True

    def add(self, raw, source):
        """Remembers the file specification ``raw``; ``False`` when the scan must stop."""
        if not self.spend():
            return False
        spec = _read(self.doc, raw)
        if not (_is_dict(spec) or isinstance(spec, (bytes, HexString))):
            return True
        key = _identity(raw)
        record = self._records.get(key)
        if record is None:
            if len(self.records) >= _MAX_ATTACHMENTS:
                _log.warning("The attachment scan stopped after %d file specifications",
                             _MAX_ATTACHMENTS)
                self.truncated = True
                return False
            record = self._records[key] = (spec, [])
            self.records.append(record)
        if len(record[1]) < _MAX_SOURCES:
            record[1].append(source)
        return True


def _walk_name_tree(scan, root):
    """Adds the values of a name tree: depth first, each node once, bounded."""
    doc = scan.doc
    stack = [(root, 0)]
    visited = set()
    nodes = 0
    while stack:
        raw, depth = stack.pop()
        nodes += 1
        if nodes > _MAX_TREE_NODES:
            _log.warning("The embedded files name tree scan stopped after %d nodes",
                         _MAX_TREE_NODES)
            scan.truncated = True
            return
        if not scan.spend():
            return
        node = _read(doc, raw)
        key = _identity(raw)
        if not _is_dict(node) or key in visited:
            continue
        visited.add(key)
        names = _get(node, "Names")
        if isinstance(names, list):
            items = _bounded(names, 2 * _MAX_ENTRIES)
            for index in range(0, len(items) - 1, 2):
                tree_name = _text(_read(doc, items[index]))
                if not scan.add(items[index + 1], AttachmentSource("name_tree", None, tree_name)):
                    return
        kids = _get(node, "Kids")
        if isinstance(kids, list):
            if depth < _MAX_TREE_DEPTH:
                items = _bounded(kids, _MAX_TREE_NODES + 1)
                stack.extend((kid, depth + 1) for kid in reversed(items))
            elif len(kids) > 0:
                _log.warning("The embedded files name tree is nested deeper than %d levels",
                             _MAX_TREE_DEPTH)
                scan.truncated = True


def _add_array(scan, array, kind, page_number):
    if not isinstance(array, list):
        return True
    for raw in _bounded(array, _MAX_ENTRIES):
        if not scan.add(raw, AttachmentSource(kind, page_number, None)):
            return False
    return True


def _scan_pages(scan):
    """Adds the file specifications of every page: annotations, ``/AF`` entries."""
    doc = scan.doc
    number = 0
    while True:
        number += 1
        if not scan.spend():
            return
        try:
            page = doc.page(number)
        except IndexError:
            return
        except ParserLimitError:
            raise
        except PDFException:
            _log.warning("Cannot read page %d while looking for attachments", number,
                         exc_info=True)
            return
        if not _is_dict(page):
            continue
        if not _add_array(scan, _get(page, "AF"), "page_af", number):
            return
        annotations = _get(page, "Annots")
        if not isinstance(annotations, list):
            continue
        for raw in _bounded(annotations, _MAX_ENTRIES):
            if not scan.spend():
                return
            annotation = _read(doc, raw)
            if not _is_dict(annotation):
                continue
            if _get(annotation, "Subtype") == "FileAttachment":
                spec = dict.get(annotation, "FS")
                if spec is not None and not scan.add(
                        spec, AttachmentSource("annotation", number, None)):
                    return
            if not _add_array(scan, _get(annotation, "AF"), "annotation_af", number):
                return


def _embedded_stream(spec, problems):
    """(embedded file stream, its key) of a file specification dictionary."""
    files = _get(spec, "EF")
    if files is None:
        return None
    if not _is_dict(files):
        problems.append("/EF is not a dictionary")
        return None
    for key in _EMBEDDED_KEYS:
        value = _get(files, key)
        if isinstance(value, Stream):
            if key != "F" and _get(files, "F") is None:
                problems.append("/EF has no /F entry, the /{} stream is used".format(key))
            return value
        if value is not None:
            problems.append("/EF /{} is not a stream".format(key))
    problems.append("/EF has no embedded file stream")
    return None


def _collection_item(spec, schema_types, problems):
    item = _get(spec, "CI")
    if item is None:
        return ()
    if not _is_dict(item):
        problems.append("/CI is not a dictionary")
        return ()
    entries = []
    for key in itertools.islice(dict.keys(item), _MAX_COLLECTION_ENTRIES):
        if not isinstance(key, str) or key == "Type":
            continue
        value = _get(item, key)
        prefix = None
        if _is_dict(value):
            prefix = _text(_get(value, "P"))
            value = _get(value, "D")
        if isinstance(value, (bytes, HexString)):
            value = _text(value)
            if schema_types.get(key) == "D" and value is not None:
                try:
                    value = from_pdf_datetime(value)
                except (ValueError, TypeError, OverflowError):
                    pass
        elif not isinstance(value, str):
            value = _number(value)
        entries.append(CollectionEntry(key, value, prefix))
    return tuple(entries)


def _build_attachment(doc, spec, sources, schema_types):
    problems = []
    tree_name = next((source.name for source in sources if source.name is not None), None)
    if not _is_dict(spec):
        # a simple file specification: just a string naming a file
        name = _text(spec)
        return Attachment(
            doc=doc, name=name or tree_name, file_name=name, tree_name=tree_name,
            sources=sources,
            problems=("the file specification is a string: it names a file outside this PDF",))
    names = dict((key, _text(_get(spec, key))) for key in ("UF", "F", "DOS", "Mac", "Unix"))
    stream = _embedded_stream(spec, problems)
    size = created = modified = created_raw = modified_raw = checksum = mime = None
    if stream is not None:
        mime = _name(_attr(stream, "Subtype"))
        params = _attr(stream, "Params")
        if _is_dict(params):
            size = _int(_get(params, "Size"))
            if size is None and _get(params, "Size") is not None:
                problems.append("/Params /Size is not an integer")
            elif size is not None and size < 0:
                problems.append("/Params /Size is negative")
                size = None
            created, created_raw = _date(_get(params, "CreationDate"), "CreationDate", problems)
            modified, modified_raw = _date(_get(params, "ModDate"), "ModDate", problems)
            value = _get(params, "CheckSum")
            checksum = _bytes(value)
            if value is not None and checksum is None:
                problems.append("/Params /CheckSum is not a string")
        elif params is not None:
            problems.append("/Params is not a dictionary")
    name = next((names[key] for key in ("UF", "F", "DOS", "Mac", "Unix") if names[key]), None)
    return Attachment(
        doc=doc, stream=stream,
        name=name or tree_name or None,
        unicode_name=names["UF"], file_name=names["F"], dos_name=names["DOS"],
        mac_name=names["Mac"], unix_name=names["Unix"], tree_name=tree_name,
        description=_text(_get(spec, "Desc")), mime_type=mime, declared_size=size,
        created=created, modified=modified, created_raw=created_raw,
        modified_raw=modified_raw, checksum=checksum,
        relationship=_name(_get(spec, "AFRelationship")),
        file_system=_name(_get(spec, "FS")), has_embedded_data=stream is not None,
        sources=sources, collection_item=_collection_item(spec, schema_types, problems),
        problems=problems)


def _collection(doc):
    """The catalog ``/Collection`` dictionary, or ``None``."""
    root = doc.root
    if not _is_dict(root):
        return None
    collection = _get(root, "Collection")
    return collection if _is_dict(collection) else None


def _schema_fields(collection):
    """(tuple of CollectionField, truncated) of a ``/Collection`` dictionary."""
    schema = _get(collection, "Schema")
    if not _is_dict(schema):
        return (), False
    fields = []
    truncated = False
    for key in dict.keys(schema):
        if not isinstance(key, str) or key == "Type":
            continue
        if len(fields) >= _MAX_COLLECTION_ENTRIES:
            _log.warning("The portfolio schema was cut off after %d fields",
                         _MAX_COLLECTION_ENTRIES)
            truncated = True
            break
        field = _get(schema, key)
        if not _is_dict(field):
            continue
        visible, editable = _get(field, "V"), _get(field, "E")
        fields.append(CollectionField(
            key=key, name=_text(_get(field, "N")), field_type=_name(_get(field, "Subtype")),
            order=_int(_get(field, "O")),
            visible=visible if isinstance(visible, bool) else None,
            editable=editable if isinstance(editable, bool) else None))
    return tuple(fields), truncated


def _sort_of(collection):
    sort = _get(collection, "Sort")
    if not _is_dict(sort):
        return ()
    keys = _get(sort, "S")
    ascending = _get(sort, "A")
    keys = _bounded(keys, _MAX_COLLECTION_ENTRIES) if isinstance(keys, list) else [keys]
    flags = _bounded(ascending, _MAX_COLLECTION_ENTRIES) if isinstance(ascending, list) \
        else [ascending]
    result = []
    for index, key in enumerate(keys):
        key = _name(key)
        if key is None:
            continue
        flag = flags[index] if index < len(flags) else True
        result.append((key, flag if isinstance(flag, bool) else True))
    return tuple(result)


def _find_portfolio(doc):
    """:class:`Portfolio` of ``doc``, or ``None`` when the catalog has no ``/Collection``."""
    collection = _collection(doc)
    if collection is None:
        return None
    fields, truncated = _schema_fields(collection)
    view = _name(_get(collection, "View"))
    return Portfolio(
        schema=fields, view=view, initial_document=_text(_get(collection, "D")),
        sort=_sort_of(collection), truncated=truncated)


def _find_attachments(doc):
    """:class:`AttachmentList` of every file specification of ``doc``."""
    scan = _Scan(doc)
    root = doc.root
    if _is_dict(root):
        names = _get(root, "Names")
        tree = dict.get(names, "EmbeddedFiles") if _is_dict(names) else None
        if tree is not None:
            _walk_name_tree(scan, tree)
        if not scan.truncated:
            _add_array(scan, _get(root, "AF"), "catalog_af", None)
        if not scan.truncated:
            _scan_pages(scan)
    schema_types = {}
    if scan.records:
        collection = _collection(doc)
        if collection is not None:
            schema_types = dict((field.key, field.field_type)
                                for field in _schema_fields(collection)[0])
    result = []
    for spec, sources in scan.records:
        try:
            result.append(_build_attachment(doc, spec, tuple(sources), schema_types))
        except ParserLimitError:
            raise
        except PDFException:
            _log.warning("Cannot read a file specification", exc_info=True)
    return AttachmentList(result, scan.truncated)
