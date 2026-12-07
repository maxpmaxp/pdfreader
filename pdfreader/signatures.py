"""Read-only extraction of digital signature metadata.

Everything here reports what the file stores. No signature, digest or
certificate is verified, and no trust decision is made.
"""
import itertools
import logging
import re

from .exceptions import ParserLimitError, PDFException
from .types.native import HexString, IndirectReference
from .utils import decode_pdf_text_string, from_pdf_datetime

_log = logging.getLogger(__name__)

#: Most field nodes visited in one document; a larger tree is cut off.
_MAX_FIELD_NODES = 100000
#: Deepest field nesting followed.
_MAX_FIELD_DEPTH = 64
#: Largest ``/Contents`` gap read from the file to compare with ``/Contents``.
_MAX_CONTENTS_GAP = 16 * 1024 * 1024

_WHITESPACE = re.compile(br"[\x00\t\n\x0c\r ]+")
_HEX_DIGITS = re.compile(br"^[0-9A-Fa-f]*$")


class Signature(object):
    """One signature (or document timestamp) as stored in the file.

    All values are reported as stored and are **not verified**. Instances are
    read-only; build them with :attr:`pdfreader.document.PDFDocument.signatures`.

    .. attribute:: field_name

       Fully qualified name of the signature field (partial names joined with
       ``.``), or ``None`` when the signature is not held by a named field.

    .. attribute:: filter, sub_filter

       ``/Filter`` and ``/SubFilter`` names (``adbe.pkcs7.detached``,
       ``ETSI.CAdES.detached``, ``ETSI.RFC3161``...), or ``None``.

    .. attribute:: byte_range

       The ``/ByteRange`` numbers as a tuple (empty when the entry is missing
       or is not an array of integers).

    .. attribute:: contents

       The ``/Contents`` bytes (a CMS/PKCS#7 object for the usual filters)
       without the zero padding that follows the outer BER (usually DER)
       structure, or ``None``
       when the entry is missing or is not a string.

    .. attribute:: signing_time

       ``/M`` as a :class:`datetime.datetime`, or ``None`` when it is missing
       or is not a PDF date. ``signing_time_raw`` is the stored text.
       The signer claims this time; it is not a trusted timestamp.

    .. attribute:: name, reason, location, contact_info

       ``/Name``, ``/Reason``, ``/Location`` and ``/ContactInfo`` decoded as
       text strings, or ``None``.

    .. attribute:: is_doc_timestamp

       ``True`` for a document timestamp (``/Type /DocTimeStamp`` or
       ``/SubFilter /ETSI.RFC3161``).

    .. attribute:: certificates

       Tuple of DER-encoded certificates found in the ``/Contents`` CMS
       ``certificates`` set and in the ``/Cert`` entry. Empty when none were
       found. Only the container is read (BER definite or indefinite
       lengths); no certificate is parsed.

    .. attribute:: byte_range_valid

       ``True`` when ``/ByteRange`` has four non-negative integers that lie
       inside the file, do not overlap, and the gap between the two ranges is
       exactly the ``/Contents`` hexadecimal string.

    .. attribute:: signed_length

       Number of file bytes the byte range reaches (the end of its second
       range), or ``None`` when ``byte_range_valid`` is false.

    .. attribute:: trailing_bytes

       Number of file bytes after ``signed_length`` (an incremental update
       appended after signing, or other data), or ``None`` when
       ``byte_range_valid`` is false.

    .. attribute:: covers_whole_file

       ``True`` when ``byte_range_valid`` and the ranges start at byte 0 and
       end at the last byte of the file. This is a structural fact about
       the stored numbers, not a statement that the signature is valid.
    """

    __slots__ = (
        "field_name", "filter", "sub_filter", "byte_range", "contents",
        "signing_time", "signing_time_raw", "name", "reason", "location",
        "contact_info", "is_doc_timestamp", "certificates",
        "byte_range_valid", "signed_length", "trailing_bytes",
        "covers_whole_file",
    )

    def __init__(self, field_name=None, filter=None, sub_filter=None,
                 byte_range=(), contents=None, signing_time=None,
                 signing_time_raw=None, name=None, reason=None,
                 location=None, contact_info=None, is_doc_timestamp=False,
                 certificates=(), byte_range_valid=False, signed_length=None,
                 trailing_bytes=None, covers_whole_file=False):
        values = (
            field_name, filter, sub_filter, tuple(byte_range), contents,
            signing_time, signing_time_raw, name, reason, location,
            contact_info, bool(is_doc_timestamp), tuple(certificates),
            bool(byte_range_valid), signed_length, trailing_bytes,
            bool(covers_whole_file),
        )
        for slot, value in zip(self.__slots__, values):
            object.__setattr__(self, slot, value)

    def __setattr__(self, name, value):
        raise AttributeError("Signature is read-only")

    def __delattr__(self, name):
        raise AttributeError("Signature is read-only")

    @property
    def has_certificate(self):
        """ ``True`` when :attr:`certificates` is not empty """
        return bool(self.certificates)

    def _key(self):
        return tuple(getattr(self, slot) for slot in self.__slots__)

    def __eq__(self, other):
        if not isinstance(other, Signature):
            return NotImplemented
        return self._key() == other._key()

    def __ne__(self, other):
        result = self.__eq__(other)
        return result if result is NotImplemented else not result

    def __hash__(self):
        return hash(self._key())

    def __repr__(self):
        return (
            "Signature(field_name={!r}, sub_filter={!r}, name={!r}, "
            "signing_time={!r}, covers_whole_file={!r})".format(
                self.field_name, self.sub_filter, self.name,
                self.signing_time, self.covers_whole_file)
        )


# -- BER / DER ---------------------------------------------------------------

#: Largest CMS blob whose structure is read.
_MAX_CMS_LENGTH = 16 * 1024 * 1024
#: Deepest nesting of indefinite-length elements followed.
_MAX_BER_DEPTH = 32
#: Most elements walked inside indefinite-length elements for one blob.
_MAX_BER_ELEMENTS = 100000


class _Budget(object):
    """ Elements still allowed to be walked for one blob """
    __slots__ = ("left",)

    def __init__(self):
        self.left = _MAX_BER_ELEMENTS


def _read_tlv(data, pos, end, budget=None, depth=0):
    """ (tag, value start, value end, element end) of the BER element at ``pos``.

    Returns ``None`` when the element is not well formed inside ``data[:end]``.
    Only single-byte tags are understood. A definite length is followed
    directly. An indefinite length (``0x80``, constructed elements only) is
    resolved by walking the children up to the end-of-contents octets
    ``00 00``; the walk is bounded by ``_MAX_BER_DEPTH`` and
    ``_MAX_BER_ELEMENTS``. For an indefinite element the value end is the
    position of the end-of-contents octets and the element end is after them.
    """
    if pos + 2 > end:
        return None
    tag = data[pos]
    if tag & 0x1f == 0x1f:
        return None
    first = data[pos + 1]
    pos += 2
    if first == 0x80:
        if not tag & 0x20 or depth >= _MAX_BER_DEPTH:
            return None
        if budget is None:
            budget = _Budget()
        start = pos
        while True:
            if pos + 2 > end:
                return None                   # end-of-contents octets missing
            if data[pos] == 0 and data[pos + 1] == 0:
                return tag, start, pos, pos + 2
            budget.left -= 1
            if budget.left < 0:
                return None
            child = _read_tlv(data, pos, end, budget, depth + 1)
            if child is None:
                return None
            pos = child[3]
    if first < 0x80:
        length = first
    else:
        count = first & 0x7f
        if count > 4 or pos + count > end:
            return None
        length = int.from_bytes(data[pos:pos + count], "big")
        pos += count
    if pos + length > end:
        return None
    return tag, pos, pos + length, pos + length


def _trim_padding(data):
    """ ``data`` without the zero padding after its outer BER element.

    The outer element may use definite or indefinite lengths. A blob that is
    not one well-formed element loses its trailing zeros instead. """
    if data[:1] == b"\x30" and len(data) <= _MAX_CMS_LENGTH:
        element = _read_tlv(data, 0, len(data))
        if element is not None and not data[element[3]:].strip(b"\x00"):
            return data[:element[3]]
    return data.rstrip(b"\x00")


def _cms_certificates(data):
    """ DER certificates in the ``certificates`` set of a CMS SignedData.

    ``data`` may use BER definite and indefinite lengths. A certificate whose
    own outer length is definite is returned as stored (its bytes are sliced
    from ``data``, so they are DER when the writer produced DER). A certificate
    whose outer length is indefinite is skipped: it is not DER and cannot be
    turned into the signed encoding. """
    certificates = []
    if len(data) > _MAX_CMS_LENGTH:
        return certificates
    budget = _Budget()
    try:
        outer = _read_tlv(data, 0, len(data), budget)       # ContentInfo
        if outer is None or outer[0] != 0x30:
            return certificates
        oid = _read_tlv(data, outer[1], outer[2], budget)
        if oid is None or oid[0] != 0x06:
            return certificates
        explicit = _read_tlv(data, oid[3], outer[2], budget)  # [0] EXPLICIT
        if explicit is None or explicit[0] != 0xa0:
            return certificates
        signed = _read_tlv(data, explicit[1], explicit[2], budget)  # SignedData
        if signed is None or signed[0] != 0x30:
            return certificates
        pos = signed[1]
        # version, digestAlgorithms, encapContentInfo
        for expected in (0x02, 0x31, 0x30):
            item = _read_tlv(data, pos, signed[2], budget)
            if item is None or item[0] != expected:
                return certificates
            pos = item[3]
        item = _read_tlv(data, pos, signed[2], budget)
        if item is None or item[0] != 0xa0:
            return certificates                              # no certificates
        pos = item[1]
        while pos < item[2]:
            element = _read_tlv(data, pos, item[2], budget)
            if element is None:
                break
            definite = data[pos + 1] != 0x80
            if element[0] == 0x30 and definite:
                certificates.append(bytes(data[pos:element[3]]))
            pos = element[3]
    except (IndexError, ValueError):
        _log.debug("Unreadable CMS structure in signature contents")
    return certificates


# -- helpers -----------------------------------------------------------------

def _is_dict(value):
    return isinstance(value, dict)


def _text(value):
    if isinstance(value, (bytes, HexString)):
        return decode_pdf_text_string(value)
    return None


def _name(value):
    return str(value) if isinstance(value, str) and \
        not isinstance(value, HexString) else None


def _is_signature_dictionary(value):
    return _is_dict(value) and (
        value.get("Type") in ("Sig", "DocTimeStamp") or "ByteRange" in value
    )


def _raw_items(array):
    """ The unresolved items of an array object """
    return list.__iter__(array)


class _FieldScan(object):
    """ Outcome of one walk over the AcroForm field tree: ``truncated`` is set
    when a limit cut the walk short. """

    __slots__ = ("truncated",)

    def __init__(self):
        self.truncated = False


def _bounded_items(array, scan=None):
    """ At most ``_MAX_FIELD_NODES`` unresolved items of an array, in reverse order """
    items = list(itertools.islice(_raw_items(array), _MAX_FIELD_NODES + 1))
    if len(items) > _MAX_FIELD_NODES:
        _log.warning("Field tree array cut off after %d entries", _MAX_FIELD_NODES)
        if scan is not None:
            scan.truncated = True
        del items[_MAX_FIELD_NODES:]
    items.reverse()
    return items


def _contents_bytes(value):
    """ (bytes, hexadecimal digits or None) of a /Contents value, or (None, None) """
    if isinstance(value, HexString):
        digits = "".join(value.split())
        if len(digits) % 2:
            digits += "0"
        try:
            return bytes.fromhex(digits), digits
        except ValueError:
            return None, None
    if isinstance(value, bytes):
        return bytes(value), None
    return None, None


def _byte_range(value):
    if not isinstance(value, list):
        return ()
    items = list(value)  # iterating an array object resolves its items
    if all(isinstance(item, int) and not isinstance(item, bool)
           for item in items):
        return tuple(items)
    return ()


def _file_length(fileobj):
    position = fileobj.tell()
    try:
        fileobj.seek(0, 2)
        return fileobj.tell()
    finally:
        fileobj.seek(position)


def _read_range(fileobj, start, length):
    position = fileobj.tell()
    try:
        fileobj.seek(start)
        return fileobj.read(length)
    finally:
        fileobj.seek(position)


def _check_byte_range(fileobj, byte_range, contents, digits):
    """ (valid, signed_length, trailing_bytes, covers_whole_file) """
    invalid = (False, None, None, False)
    if len(byte_range) != 4 or min(byte_range) < 0 or contents is None:
        return invalid
    first, first_length, second, second_length = byte_range
    gap_start = first + first_length
    if second < gap_start:
        return invalid
    file_length = _file_length(fileobj)
    if second + second_length > file_length:
        return invalid
    gap = second - gap_start
    if gap < 2 or gap > _MAX_CONTENTS_GAP:
        return invalid
    stored = _read_range(fileobj, gap_start, gap)
    if len(stored) != gap:
        return invalid
    if digits is not None:
        # whitespace is allowed inside the string, not around it
        inner = _WHITESPACE.sub(b"", stored[1:-1])
        if stored[:1] != b"<" or stored[-1:] != b">" or not _HEX_DIGITS.match(inner):
            return invalid
        if len(inner) % 2:
            inner += b"0"
        if inner.lower() != digits.encode("ascii").lower():
            return invalid
    else:
        # the specification requires a hexadecimal string for a signature value;
        # a literal string is not compared with the gap, so it is not trusted
        return invalid
    signed_length = second + second_length
    trailing = file_length - signed_length
    return True, signed_length, trailing, first == 0 and trailing == 0


def _certificate_entries(value):
    """ DER certificates of a /Cert entry: one string or an array of strings """
    items = list(value) if isinstance(value, list) else [value]
    result = []
    for item in items:
        data = _contents_bytes(item)[0]
        if data:
            result.append(data)
    return result


def _build_signature(doc, sig, field_name):
    """ :class:`Signature` from a signature dictionary """
    contents, digits = _contents_bytes(sig.get("Contents"))
    byte_range = _byte_range(sig.get("ByteRange"))
    certificates = []
    if contents is not None:
        contents_trimmed = _trim_padding(contents)
        certificates.extend(_cms_certificates(contents_trimmed))
    else:
        contents_trimmed = None
    for certificate in _certificate_entries(sig.get("Cert")):
        if certificate not in certificates:
            certificates.append(certificate)

    try:
        coverage = _check_byte_range(
            doc._input.fileobj, byte_range, contents, digits)
    except (OSError, ValueError):
        coverage = (False, None, None, False)

    signing_time = None
    signing_time_raw = _text(sig.get("M"))
    if signing_time_raw is not None:
        try:
            signing_time = from_pdf_datetime(signing_time_raw)
        except (ValueError, TypeError):
            signing_time = None

    sub_filter = _name(sig.get("SubFilter"))
    return Signature(
        field_name=field_name,
        filter=_name(sig.get("Filter")),
        sub_filter=sub_filter,
        byte_range=byte_range,
        contents=contents_trimmed,
        signing_time=signing_time,
        signing_time_raw=signing_time_raw,
        name=_text(sig.get("Name")),
        reason=_text(sig.get("Reason")),
        location=_text(sig.get("Location")),
        contact_info=_text(sig.get("ContactInfo")),
        is_doc_timestamp=(
            sig.get("Type") == "DocTimeStamp" or sub_filter == "ETSI.RFC3161"),
        certificates=certificates,
        byte_range_valid=coverage[0],
        signed_length=coverage[1],
        trailing_bytes=coverage[2],
        covers_whole_file=coverage[3],
    )


def _resolve(doc, raw):
    """ (identity key, resolved object) of a raw value of a container """
    key = (raw.num, raw.gen) if isinstance(raw, IndirectReference) else id(raw)
    try:
        return key, doc.build(raw, lazy=True)
    except ParserLimitError:
        raise
    except PDFException:
        _log.warning("Cannot read an object of the signature scan", exc_info=True)
        return key, None


class _FieldNode(object):
    """ One dictionary of the AcroForm field tree.

    ``key`` identifies the object, ``node`` is the resolved dictionary,
    ``name`` the qualified name down to this node (``None`` when no partial name
    has been seen), ``partial`` its own partial name (``None`` when missing or
    empty), ``parent`` the node above in the tree and ``depth`` the nesting
    level (0 for the entries of ``/Fields``). """

    __slots__ = ("key", "node", "name", "partial", "parent", "depth")

    def __init__(self, key, node, name, partial, parent, depth):
        self.key = key
        self.node = node
        self.name = name
        self.partial = partial
        self.parent = parent
        self.depth = depth

    def inherited(self, entry):
        """ The nearest value of ``entry`` on this node or on the nodes above it """
        current = self
        while current is not None:
            value = current.node.get(entry)
            if value is not None:
                return value
            current = current.parent
        return None

    def inherited_name(self, entry):
        """ The nearest name-typed value of ``entry`` on this node or above it """
        current = self
        while current is not None:
            value = _name(current.node.get(entry))
            if value:
                return value
            current = current.parent
        return None


def _iter_field_nodes(doc, fields, scan=None):
    """ Yields a ``_FieldNode`` for each dictionary below the ``/Fields`` array
    ``fields``, depth first in document order, each object once.

    The walk is bounded: it follows at most ``_MAX_FIELD_DEPTH`` levels and
    visits at most ``_MAX_FIELD_NODES`` entries (repeated and unreadable ones
    included). A cut-off sets ``scan.truncated``. Loops are broken by never
    visiting an object twice. """
    stack = [(raw, None, 0) for raw in _bounded_items(fields, scan)]
    visited = set()
    nodes = 0
    while stack:
        raw, parent, depth = stack.pop()
        nodes += 1  # every entry counts, also repeated or unreadable ones
        if nodes > _MAX_FIELD_NODES:
            _log.warning("Field tree scan stopped after %d entries", _MAX_FIELD_NODES)
            if scan is not None:
                scan.truncated = True
            break
        key, node = _resolve(doc, raw)
        if not _is_dict(node) or key in visited:
            continue
        visited.add(key)
        partial = _text(node.get("T")) or None
        name = parent.name if parent is not None else None
        if partial:
            name = partial if not name else name + "." + partial
        current = _FieldNode(key, node, name, partial, parent, depth)
        yield current
        kids = node.get("Kids")
        if isinstance(kids, list):
            if depth < _MAX_FIELD_DEPTH:
                for kid in _bounded_items(kids, scan):
                    stack.append((kid, current, depth + 1))
            elif scan is not None and len(kids) > 0:
                scan.truncated = True


def _iter_signature_dictionaries(doc):
    """ Yields (field name, signature dictionary), each dictionary once """
    root = doc.root
    if not _is_dict(root):
        return
    seen = set()

    acro_form = root.get("AcroForm")
    fields = acro_form.get("Fields") if _is_dict(acro_form) else None
    if isinstance(fields, list):
        for field in _iter_field_nodes(doc, fields):
            raw = dict.get(field.node, "V")
            if raw is None:
                continue
            value_key, value = _resolve(doc, raw)
            if _is_dict(value) and value_key not in seen and (
                    field.inherited_name("FT") == "Sig" or _is_signature_dictionary(value)):
                seen.add(value_key)
                yield field.name, value

    permissions = root.get("Perms")
    if _is_dict(permissions):
        for entry in ("DocMDP", "DocTimeStamp"):
            raw = dict.get(permissions, entry)
            if raw is None:
                continue
            key, value = _resolve(doc, raw)
            if _is_dict(value) and key not in seen:
                seen.add(key)
                yield None, value


def _find_signatures(doc):
    """ List of :class:`Signature` for the signed signature fields of ``doc`` """
    result = []
    for field_name, sig in _iter_signature_dictionaries(doc):
        try:
            result.append(_build_signature(doc, sig, field_name))
        except ParserLimitError:
            raise
        except PDFException:
            _log.warning("Cannot read a signature dictionary", exc_info=True)
    return result
