"""Explicit, validated sidecar indexes for repeated PDF opens."""

import base64
import errno
import hashlib
import json
import logging
import os
import stat
import struct
import tempfile
import time
from collections import namedtuple
from decimal import Decimal

from .exceptions import IndexFormatError, PersistentIndexError
from .types import (
    Comment,
    HexString,
    IndirectReference,
    Name,
    String,
)
from .types.filestructure import PDFTrailer
from .types.xref import (
    TYPE_COMPRESSED,
    TYPE_FREE,
    TYPE_IN_USE,
    BaseXrefEntry,
    CompressedObjEntry,
    XRef,
    XRefEntry,
)


log = logging.getLogger(__name__)

_IndexData = namedtuple("_IndexData", "trailer xrefs page_sources")
_MAGIC = b"PDFREADER-INDEX\x00"
_RECORD = struct.Struct(">BQQQQ")


class PersistentIndex(object):
    """Application-controlled storage for a read-only PDF lookup sidecar.

    Loading is automatic only when an instance is passed to PDFDocument.
    Saving and removal are always explicit. The sidecar is a bounded binary
    envelope, never executable or object-pickled data.

    ``verify`` selects how the sidecar is tied to the PDF it describes:

    * ``"full"`` (default): SHA-256 of the whole file plus size, device,
      inode and modification time.
    * ``"content"``: SHA-256 of the whole file plus size only, so a copied or
      touched file still matches.
    * ``"fast"``: size, modification time and a SHA-256 over sampled blocks
      (the head, the tail and evenly spaced blocks; the whole file when it is
      at most 256 KiB). Cost does not grow with file size, but a change that
      keeps the size and modification time and avoids every sampled block is
      not detected. Sources without a modification time fall back to
      ``"content"``.

    A sidecar is only used by an index created with the same mode.
    """

    format_name = "pdfreader-index"
    format_version = 2
    max_index_bytes = 64 * 1024 * 1024
    max_xref_sections = 4096
    max_xref_entries = 2000000
    max_page_sources = 2000000
    _max_value_depth = 32
    _max_container_items = 1000000
    _max_string_bytes = 4 * 1024 * 1024

    #: Accepted ``verify`` modes; see the class docstring.
    verify_modes = ("full", "content", "fast")

    def __init__(self, path, verify="full"):
        if verify not in self.verify_modes:
            raise ValueError(
                "verify must be one of: " + ", ".join(self.verify_modes)
            )
        self.path = os.fsdecode(os.fspath(path))
        self.verify = verify
        self.last_load_status = "not_loaded"
        self._last_fingerprint = None

    def load(self, fileobj):
        """Return validated metadata, or None for an unusable sidecar."""
        try:
            signature = _stat_signature(fileobj)
            fingerprint = _fingerprint(fileobj, self.verify)
            self._last_fingerprint = fingerprint
            if not os.path.isfile(self.path):
                self.last_load_status = "missing"
                return None

            with open(self.path, "rb") as source:
                encoded = source.read(self.max_index_bytes + 1)
            if len(encoded) > self.max_index_bytes:
                raise IndexFormatError("index is too large")

            prefix_size = len(_MAGIC)
            if len(encoded) < prefix_size + 4 + 32 \
                    or encoded[:prefix_size] != _MAGIC:
                raise IndexFormatError("index envelope is invalid")
            header_size = struct.unpack(
                ">I", encoded[prefix_size:prefix_size + 4]
            )[0]
            header_start = prefix_size + 4
            header_end = header_start + header_size
            if header_end > len(encoded):
                raise IndexFormatError("index header is truncated")
            payload = json.loads(
                encoded[header_start:header_end].decode("utf-8"),
                parse_constant=_reject_json_constant,
            )
            counts = payload.get("xref_counts")
            if not isinstance(counts, list) or not counts:
                raise IndexFormatError("index xref counts are missing")
            if any(
                not isinstance(count, int)
                or isinstance(count, bool)
                or count < 0
                or count > self.max_index_bytes // _RECORD.size
                for count in counts
            ):
                raise IndexFormatError("index xref counts are invalid")
            if len(counts) > self.max_xref_sections:
                raise IndexFormatError("index has too many xref sections")
            total_records = sum(counts)
            if total_records > self.max_xref_entries:
                raise IndexFormatError("index has too many xref entries")
            record_end = header_end + total_records * _RECORD.size
            if record_end + 32 != len(encoded):
                raise IndexFormatError("index record section is invalid")
            records = encoded[header_end:record_end]
            footer_digest = encoded[record_end:]
            supplied_digest = payload.get("index_sha256")
            if not isinstance(supplied_digest, str):
                raise IndexFormatError("index integrity digest missing")
            digest_payload = dict(payload)
            del digest_payload["index_sha256"]
            digest = hashlib.sha256(
                _canonical_json(digest_payload) + records
            ).hexdigest()
            if (
                supplied_digest != digest
                or footer_digest != bytes.fromhex(supplied_digest)
            ):
                raise IndexFormatError("index integrity digest mismatch")

            data = self._decode_payload(payload, fingerprint, records)
            if not _unchanged(fileobj, self.verify, fingerprint, signature):
                raise PersistentIndexError("PDF changed while the index was loading")
            self.last_load_status = "loaded"
            return data
        except Exception:
            self.last_load_status = "invalid"
            log.debug(
                "Ignoring unusable PDF index %s", self.path, exc_info=True
            )
            return None

    def save(self, document):
        """Atomically publish an index built from document.

        The document must have been opened with this PersistentIndex so that
        the source fingerprint was captured before parsing. The source is
        re-fingerprinted before publication and a changed source aborts save.
        """
        if getattr(document, "_persistent_index", None) is not self:
            raise ValueError(
                "open PDFDocument with this PersistentIndex before saving"
            )
        if document.encrypt is not None:
            raise PersistentIndexError(
                "persistent indexes do not support encrypted PDFs"
            )
        input_source = getattr(document, "_input", None)
        if (
            input_source is not None
            and not input_source.source_is_unchanged()
        ):
            raise PersistentIndexError("PDF changed while the index was being built")
        fileobj = document.parser.buffer.fileobj
        self._reject_pdf_destination()
        try:
            source_stat = os.fstat(fileobj.fileno())
            index_stat = os.stat(self.path)
        except (AttributeError, OSError, ValueError):
            pass
        else:
            if (
                source_stat.st_dev == index_stat.st_dev
                and source_stat.st_ino == index_stat.st_ino
            ):
                raise PersistentIndexError("index path must not replace the PDF source")
        current_fingerprint = _fingerprint(fileobj, self.verify)
        if (
            getattr(document, "_persistent_index_fingerprint", None)
            != current_fingerprint
        ):
            raise PersistentIndexError("PDF changed while the index was being built")

        payload, records = self._encode_document(
            document, current_fingerprint
        )
        counts = payload["xref_counts"]
        if (
            len(counts) > self.max_xref_sections
            or sum(counts) > self.max_xref_entries
        ):
            raise PersistentIndexError("index xref limits exceeded")
        digest = hashlib.sha256(
            _canonical_json(payload) + records
        ).hexdigest()
        payload["index_sha256"] = digest
        header = _canonical_json(payload)
        encoded = (
            _MAGIC
            + struct.pack(">I", len(header))
            + header
            + records
            + bytes.fromhex(digest)
        )
        if len(encoded) > self.max_index_bytes:
            raise PersistentIndexError("index exceeds the configured size limit")

        directory = os.path.dirname(os.path.abspath(self.path))
        temporary_path = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="wb",
                dir=directory,
                prefix=os.path.basename(self.path) + ".",
                suffix=".tmp",
                delete=False,
            ) as target:
                temporary_path = target.name
                target.write(encoded)
                target.flush()
                os.fsync(target.fileno())
            self._copy_existing_mode(temporary_path)
            if _fingerprint(fileobj, self.verify) != current_fingerprint:
                raise PersistentIndexError("PDF changed while the index was being built")
            if (
                input_source is not None
                and not input_source.source_is_unchanged()
            ):
                raise PersistentIndexError("PDF changed while the index was being built")
            self._reject_pdf_destination()
            _replace_file(temporary_path, self.path)
            temporary_path = None
            _fsync_directory(directory)
        except OSError as error:
            raise PersistentIndexError(
                "cannot write the index: {}".format(_describe(error))
            ) from error
        finally:
            if temporary_path is not None:
                try:
                    os.remove(temporary_path)
                except OSError:
                    pass

    def _copy_existing_mode(self, temporary_path):
        """Keep the permission bits of the sidecar being replaced."""
        try:
            mode = stat.S_IMODE(os.stat(self.path).st_mode)
        except OSError:
            return
        try:
            os.chmod(temporary_path, mode)
        except OSError:
            log.debug("Could not keep the index file mode", exc_info=True)

    def _reject_pdf_destination(self):
        """Refuse to replace or remove anything but a pdfreader sidecar.

        A missing or empty file is fine. An existing file must start with the
        sidecar magic bytes; a PDF (also one whose header is not at the very
        start) or any other file raises :class:`PersistentIndexError`.
        """
        try:
            with open(self.path, "rb") as source:
                destination_header = source.read(1024)
        except FileNotFoundError:
            return
        except OSError as error:
            raise PersistentIndexError(
                "cannot inspect the index path: {}".format(_describe(error))
            ) from error
        if not destination_header:
            return
        has_pdf_marker = (
            b"%PDF-" in destination_header
            or b"%IPS-Adobe-" in destination_header
        )
        if destination_header.startswith(_MAGIC):
            try:
                with open(self.path, "rb") as source:
                    encoded = source.read(self.max_index_bytes + 1)
            except OSError:
                encoded = b""
            if self._valid_sidecar_envelope(encoded) or not has_pdf_marker:
                return
        if has_pdf_marker:
            raise PersistentIndexError("index path must not replace a PDF source")
        raise PersistentIndexError(
            "index path holds a file that is not a pdfreader index; "
            "refusing to replace or remove it"
        )

    def remove(self):
        """Remove this sidecar as an explicit lifecycle operation."""
        self._reject_pdf_destination()
        try:
            os.remove(self.path)
        except FileNotFoundError:
            pass
        except OSError as error:
            raise PersistentIndexError(
                "cannot remove the index: {}".format(_describe(error))
            ) from error

    def _encode_document(self, document, fingerprint):
        parser = document.parser
        section_counts = [len(xref) for xref in parser.trailer.xrefs]
        if (
            len(section_counts) > self.max_xref_sections
            or sum(section_counts) > self.max_xref_entries
        ):
            raise PersistentIndexError("index xref limits exceeded")

        records = bytearray()
        for xref in parser.trailer.xrefs:
            for collection in (
                xref.free,
                xref.in_use,
                xref.compressed,
                xref.unknown,
            ):
                for entry in collection.values():
                    if (
                        not isinstance(entry.type, int)
                        or entry.type < 0
                        or entry.type > 255
                    ):
                        raise PersistentIndexError(
                            "index does not support this xref entry type"
                        )
                    if entry.type == TYPE_COMPRESSED:
                        first = entry.index
                        second = entry.object_stream_number
                    elif entry.type in (TYPE_FREE, TYPE_IN_USE):
                        first = entry.offset
                        second = 0
                    else:
                        first = 0
                        second = 0
                    records.extend(
                        _RECORD.pack(
                            entry.type,
                            entry.number,
                            entry.generation,
                            first,
                            second,
                        )
                    )

        page_sources = None
        page_tree = getattr(document, "_page_tree_index", None)
        if (
            page_tree is not None
            and page_tree._complete
            and page_tree._generation == 0
        ):
            sources = page_tree._page_sources
            if len(sources) > self.max_page_sources:
                raise PersistentIndexError("index has too many page sources")
            if all(
                isinstance(source, IndirectReference) for source in sources
            ):
                page_sources = [
                    [source.num, source.gen] for source in sources
                ]

        return (
            {
                "file": fingerprint,
                "format": self.format_name,
                "format_version": self.format_version,
                "pages": page_sources,
                "parser_version": _parser_version(),
                "trailer": _encode_value(parser.trailer.params),
                "xref_counts": section_counts,
            },
            bytes(records),
        )

    def _decode_payload(self, payload, fingerprint, records):
        if not isinstance(payload, dict):
            raise IndexFormatError("index root must be an object")
        if payload.get("format") != self.format_name:
            raise IndexFormatError("unknown index format")
        if payload.get("format_version") != self.format_version:
            raise IndexFormatError("unknown index version")
        if payload.get("parser_version") != _parser_version():
            raise IndexFormatError("index parser version mismatch")
        if payload.get("file") != fingerprint:
            raise IndexFormatError("index file identity mismatch")

        trailer_params = _decode_value(payload.get("trailer"))
        if not isinstance(trailer_params, dict):
            raise IndexFormatError("index trailer must be a dictionary")
        root = trailer_params.get("Root")
        if not isinstance(root, IndirectReference):
            raise IndexFormatError("index trailer root is invalid")

        counts = payload.get("xref_counts")
        if (
            not isinstance(counts, list)
            or not counts
            or len(counts) > self.max_xref_sections
        ):
            raise IndexFormatError("index xrefs are missing")
        total_records = sum(counts)
        if total_records > self.max_xref_entries:
            raise IndexFormatError("index has too many xref entries")
        if len(records) != total_records * _RECORD.size:
            raise IndexFormatError("index xref records are truncated")
        cursor = 0
        xrefs = []
        for count in counts:
            if (
                not isinstance(count, int)
                or isinstance(count, bool)
                or count < 0
                or count > self.max_index_bytes // _RECORD.size
            ):
                raise IndexFormatError("index xref count is invalid")
            xref = XRef()
            for unused in range(count):
                record = _RECORD.unpack_from(records, cursor)
                cursor += _RECORD.size
                self._add_entry(xref, record, fingerprint["size"])
            xrefs.append(xref)

        self._validate_trailer(trailer_params, xrefs)
        pages = payload.get("pages")
        page_sources = None
        if pages is not None:
            if not isinstance(pages, list):
                raise IndexFormatError("index pages are invalid")
            if len(pages) > self.max_page_sources:
                raise IndexFormatError("index has too many page sources")
            page_sources = []
            for page in pages:
                if (
                    not isinstance(page, list)
                    or len(page) != 2
                    or _bounded_int(page[0]) is None
                    or _bounded_int(page[1]) is None
                ):
                    raise IndexFormatError("index page reference is invalid")
                page_sources.append(IndirectReference(page[0], page[1]))

        return _IndexData(
            PDFTrailer(xrefs, **trailer_params),
            xrefs,
            page_sources,
        )

    def _validate_trailer(self, trailer_params, xrefs):
        if trailer_params.get("Encrypt") is not None:
            raise IndexFormatError(
                "persistent indexes do not load encrypted PDFs"
            )

        lookup = XRef.build_lookup(xrefs)
        for name in ("Root", "Info"):
            value = trailer_params.get(name)
            if value is None:
                continue
            if isinstance(value, IndirectReference):
                entry = lookup.get(value.num)
                if (
                    entry is None
                    or entry.is_free
                    or entry.is_unknown
                    or entry.generation != value.gen
                ):
                    raise IndexFormatError("index trailer reference is invalid")
            elif name == "Root" or not isinstance(value, dict):
                raise IndexFormatError("index trailer field is invalid")

        identifier = trailer_params.get("ID", trailer_params.get("Id"))
        if identifier is not None and (
            not isinstance(identifier, list)
            or not identifier
            or any(
                not isinstance(item, (String, HexString))
                for item in identifier
            )
        ):
            raise IndexFormatError("index trailer identifier is invalid")

    def _add_entry(self, xref, record, file_size):
        typ, number, generation, first, second = record
        if number < 0 or generation < 0:
            raise IndexFormatError("index xref entry fields are invalid")

        if typ in (TYPE_FREE, TYPE_IN_USE):
            if typ == TYPE_IN_USE and first > file_size:
                raise IndexFormatError("index xref offset is invalid")
            xref.add_entry(XRefEntry(first, number, generation, typ))
            return

        if typ == TYPE_COMPRESSED:
            xref.add_entry(
                CompressedObjEntry(number, first, second)
            )
        else:
            xref.add_entry(BaseXrefEntry(number, generation, typ))

    def _valid_sidecar_envelope(self, encoded):
        try:
            prefix_size = len(_MAGIC)
            if len(encoded) < prefix_size + 4 + 32 \
                    or encoded[:prefix_size] != _MAGIC:
                return False
            header_size = struct.unpack(
                ">I", encoded[prefix_size:prefix_size + 4]
            )[0]
            header_start = prefix_size + 4
            header_end = header_start + header_size
            if header_end > len(encoded):
                return False
            payload = json.loads(
                encoded[header_start:header_end].decode("utf-8"),
                parse_constant=_reject_json_constant,
            )
            counts = payload.get("xref_counts")
            if not isinstance(counts, list) or not counts:
                return False
            total_records = sum(counts)
            record_end = header_end + total_records * _RECORD.size
            if record_end + 32 != len(encoded):
                return False
            supplied_digest = payload.get("index_sha256")
            if not isinstance(supplied_digest, str):
                return False
            digest_payload = dict(payload)
            del digest_payload["index_sha256"]
            digest = hashlib.sha256(
                _canonical_json(digest_payload)
                + encoded[header_end:record_end]
            ).hexdigest()
            return (
                supplied_digest == digest
                and encoded[record_end:] == bytes.fromhex(supplied_digest)
            )
        except Exception:
            return False


def _parser_version():
    from . import __version__
    return __version__


def _reject_json_constant(value):
    raise IndexFormatError("non-finite JSON value: {}".format(value))


def _bounded_int(value):
    if not isinstance(value, int) or isinstance(value, bool):
        return None
    if value < 0 or value > 9223372036854775807:
        return None
    return value


def _bounded_signed_int(value):
    if not isinstance(value, int) or isinstance(value, bool):
        return None
    if value < -9223372036854775808 \
            or value > 9223372036854775807:
        return None
    return value


def _encode_value(value, depth=0):
    if depth > PersistentIndex._max_value_depth:
        raise IndexFormatError("index value nesting is too deep")
    if value is None:
        return ["null"]
    if isinstance(value, bool):
        return ["bool", value]
    if isinstance(value, int):
        if value < -9223372036854775808 \
                or value > 9223372036854775807:
            raise IndexFormatError("index integer is out of bounds")
        return ["int", value]
    if isinstance(value, Decimal):
        return ["decimal", str(value)]
    if isinstance(value, IndirectReference):
        return ["ref", value.num, value.gen]
    if isinstance(value, String):
        if len(value) > PersistentIndex._max_string_bytes:
            raise IndexFormatError("index string is too large")
        return ["string", _base64(value)]
    if isinstance(value, HexString):
        if len(value.encode("utf-8")) > PersistentIndex._max_string_bytes:
            raise IndexFormatError("index string is too large")
        return ["hex", str(value)]
    if isinstance(value, Name):
        if len(value.encode("utf-8")) > PersistentIndex._max_string_bytes:
            raise IndexFormatError("index string is too large")
        return ["name", str(value)]
    if isinstance(value, Comment):
        if len(value.encode("utf-8")) > PersistentIndex._max_string_bytes:
            raise IndexFormatError("index string is too large")
        return ["comment", str(value)]
    if isinstance(value, str):
        if len(value.encode("utf-8")) > PersistentIndex._max_string_bytes:
            raise IndexFormatError("index string is too large")
        return ["text", value]
    if isinstance(value, (list, tuple)):
        if len(value) > PersistentIndex._max_container_items:
            raise IndexFormatError("index array is too large")
        return [
            "array",
            [_encode_value(item, depth + 1) for item in value],
        ]
    if isinstance(value, dict):
        if len(value) > PersistentIndex._max_container_items:
            raise IndexFormatError("index dictionary is too large")
        items = []
        for key, item in sorted(value.items(), key=lambda pair: str(pair[0])):
            if not isinstance(key, str):
                raise IndexFormatError("index dictionary key is invalid")
            items.append(
                [
                    _encode_value(key, depth + 1),
                    _encode_value(item, depth + 1),
                ]
            )
        return ["dict", items]
    raise IndexFormatError("unsupported value in PDF trailer")


def _decode_value(value, depth=0):
    if depth > PersistentIndex._max_value_depth:
        raise IndexFormatError("index value nesting is too deep")
    if (
        not isinstance(value, list)
        or not value
        or not isinstance(value[0], str)
    ):
        raise IndexFormatError("encoded index value is invalid")
    tag = value[0]
    if tag == "null" and len(value) == 1:
        return None
    if tag == "bool" and len(value) == 2 and isinstance(value[1], bool):
        return value[1]
    if tag == "int" and len(value) == 2 \
            and _bounded_signed_int(value[1]) is not None:
        return value[1]
    if tag == "decimal" and len(value) == 2 and isinstance(value[1], str):
        decoded = Decimal(value[1])
        if not decoded.is_finite():
            raise IndexFormatError("non-finite index decimal")
        return decoded
    if tag == "ref" and len(value) == 3:
        number = _bounded_int(value[1])
        generation = _bounded_int(value[2])
        if number is not None and generation is not None:
            return IndirectReference(number, generation)
    if tag in ("string", "hex", "name", "comment", "text") \
            and len(value) == 2 and isinstance(value[1], str):
        if tag == "string":
            decoded = _unbase64(value[1])
            if len(decoded) > PersistentIndex._max_string_bytes:
                raise IndexFormatError("encoded index string is too large")
            return String(decoded)
        if len(value[1].encode("utf-8")) > PersistentIndex._max_string_bytes:
            raise IndexFormatError("encoded index string is too large")
        if tag == "hex":
            try:
                bytes.fromhex(value[1])
            except ValueError:
                raise IndexFormatError("invalid encoded PDF hex string")
            return HexString(value[1])
        if tag == "name":
            return Name(value[1])
        if tag == "comment":
            return Comment(value[1])
        return value[1]
    if tag == "array" and len(value) == 2 and isinstance(value[1], list):
        if len(value[1]) > PersistentIndex._max_container_items:
            raise IndexFormatError("index array is too large")
        return [
            _decode_value(item, depth + 1) for item in value[1]
        ]
    if tag == "dict" and len(value) == 2 and isinstance(value[1], list):
        if len(value[1]) > PersistentIndex._max_container_items:
            raise IndexFormatError("index dictionary is too large")
        result = {}
        for item in value[1]:
            if not isinstance(item, list) or len(item) != 2:
                raise IndexFormatError("encoded index dictionary entry is invalid")
            if isinstance(item[0], str):
                key = item[0]
            else:
                key = _decode_value(item[0], depth + 1)
                if not isinstance(key, str):
                    raise IndexFormatError("encoded index dictionary key is invalid")
            if key in result:
                raise IndexFormatError("duplicate encoded index dictionary key")
            result[key] = _decode_value(item[1], depth + 1)
        return result
    raise IndexFormatError("unknown encoded index value")


def _base64(value):
    return base64.b64encode(bytes(value)).decode("ascii")


def _unbase64(value):
    try:
        return base64.b64decode(
            value.encode("ascii"), validate=True
        )
    except (ValueError, TypeError, UnicodeEncodeError):
        raise IndexFormatError("invalid encoded PDF string")


def _canonical_json(payload):
    return json.dumps(
        payload,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _metadata(fileobj):
    try:
        descriptor = fileobj.fileno()
        stat_result = os.fstat(descriptor)
    except (AttributeError, OSError, ValueError):
        return {
            "device": None,
            "inode": None,
            "mtime_ns": None,
            "size": None,
        }
    return {
        "device": stat_result.st_dev,
        "inode": stat_result.st_ino,
        "mtime_ns": getattr(
            stat_result,
            "st_mtime_ns",
            int(stat_result.st_mtime * 1000000000),
        ),
        "size": stat_result.st_size,
    }


_FAST_FULL_LIMIT = 256 * 1024
_FAST_EDGE_BYTES = 32 * 1024
_FAST_BLOCK_BYTES = 4096
_FAST_BLOCKS = 32


def _stat_signature(fileobj):
    """Return a cheap change signature, or None without a file descriptor."""
    try:
        stat_result = os.fstat(fileobj.fileno())
    except (AttributeError, OSError, ValueError):
        return None
    return (
        stat_result.st_dev,
        stat_result.st_ino,
        stat_result.st_size,
        getattr(stat_result, "st_mtime_ns", stat_result.st_mtime),
        getattr(stat_result, "st_ctime_ns", stat_result.st_ctime),
    )


def _unchanged(fileobj, verify, fingerprint, signature):
    """Re-check the source after a load without hashing a file twice.

    A file-backed source in a hashing mode is compared by its stat signature
    (size, inode, modification and change time); the content hash was already
    taken between two identical stat results. Sampled and in-memory sources
    are cheap to fingerprint again, so they are compared exactly.
    """
    if signature is not None and verify != "fast":
        return _stat_signature(fileobj) == signature
    return _fingerprint(fileobj, verify) == fingerprint


def _sample_ranges(size):
    if size <= _FAST_FULL_LIMIT:
        return [(0, size)]
    ranges = [(0, _FAST_EDGE_BYTES), (size - _FAST_EDGE_BYTES, size)]
    span = size - _FAST_EDGE_BYTES - _FAST_BLOCK_BYTES
    for number in range(1, _FAST_BLOCKS + 1):
        start = _FAST_EDGE_BYTES + span * number // (_FAST_BLOCKS + 1)
        ranges.append((start, start + _FAST_BLOCK_BYTES))
    return ranges


def _hash_ranges(fileobj, ranges):
    digest = hashlib.sha256()
    for start, end in ranges:
        fileobj.seek(start)
        remaining = end - start
        while remaining > 0:
            chunk = fileobj.read(min(remaining, 1024 * 1024))
            if not chunk:
                raise PersistentIndexError("PDF size changed while it was sampled")
            digest.update(chunk)
            remaining -= len(chunk)
    return digest.hexdigest()


def _fingerprint(fileobj, verify="full"):
    if isinstance(fileobj, bytes):
        data = fileobj
        return {
            "device": None,
            "inode": None,
            "mtime_ns": None,
            "sha256": hashlib.sha256(data).hexdigest(),
            "size": len(data),
            "verify": "content" if verify == "fast" else verify,
        }

    before = _metadata(fileobj)
    if verify == "fast" and before["mtime_ns"] is not None \
            and before["size"] is not None:
        try:
            position = fileobj.tell()
        except (AttributeError, OSError, ValueError):
            raise PersistentIndexError("indexed PDF source must be seekable")
        try:
            sample = _hash_ranges(fileobj, _sample_ranges(before["size"]))
        except (AttributeError, OSError):
            raise PersistentIndexError("indexed PDF source must be seekable")
        finally:
            try:
                fileobj.seek(position)
            except (AttributeError, OSError):
                raise PersistentIndexError("indexed PDF source must be seekable")
        if _metadata(fileobj) != before:
            raise PersistentIndexError("PDF changed while it was being fingerprinted")
        return {
            "mtime_ns": before["mtime_ns"],
            "sample_sha256": sample,
            "size": before["size"],
            "verify": "fast",
        }

    try:
        position = fileobj.tell()
        fileobj.seek(0)
    except (AttributeError, OSError, ValueError):
        raise PersistentIndexError("indexed PDF source must be seekable")

    digest = hashlib.sha256()
    size = 0
    try:
        while True:
            chunk = fileobj.read(1024 * 1024)
            if not chunk:
                break
            digest.update(chunk)
            size += len(chunk)
    finally:
        fileobj.seek(position)

    after = _metadata(fileobj)
    if before != after:
        raise PersistentIndexError("PDF changed while it was being fingerprinted")
    if before["size"] is not None and before["size"] != size:
        raise PersistentIndexError("PDF size changed while it was being fingerprinted")
    if verify != "full":
        return {
            "sha256": digest.hexdigest(),
            "size": size,
            "verify": "content",
        }
    metadata = dict(before)
    metadata["size"] = size
    metadata["sha256"] = digest.hexdigest()
    metadata["verify"] = "full"
    return metadata


def _describe(error):
    return error.strerror or errno.errorcode.get(error.errno, "I/O error")


def _is_windows():
    return os.name == "nt"


_REPLACE_ATTEMPTS = 40
_REPLACE_DELAY = 0.05


def _replace_file(source, destination):
    """os.replace, waiting briefly while a Windows reader holds the target.

    Windows refuses to replace a file another process or thread has open
    (PermissionError). Readers only keep a sidecar open while loading it, so a
    short bounded retry lets the replace succeed instead of failing the save.
    """
    for attempt in range(_REPLACE_ATTEMPTS):
        try:
            os.replace(source, destination)
            return
        except PermissionError:
            if not _is_windows() or attempt == _REPLACE_ATTEMPTS - 1:
                raise
            time.sleep(_REPLACE_DELAY)


def _fsync_directory(directory):
    if _is_windows():
        # A directory cannot be opened with os.open (EACCES) and replacing a
        # file is already durable enough there.
        return

    def unsupported(error):
        return error.errno in {
            errno.EINVAL,
            getattr(errno, "ENOTSUP", errno.EINVAL),
            getattr(errno, "EOPNOTSUPP", errno.EINVAL),
        }

    try:
        descriptor = os.open(directory, os.O_RDONLY)
    except OSError as error:
        if not unsupported(error):
            raise
        return
    try:
        try:
            os.fsync(descriptor)
        except OSError as error:
            if not unsupported(error):
                raise
    finally:
        os.close(descriptor)
