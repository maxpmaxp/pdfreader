"""A tiny deterministic PDF writer for building pdfreader's example PDFs.

Standard library only. Output is byte-for-byte reproducible: no timestamps,
no random identifiers, fixed zlib settings. It is intentionally small; it is a
test-fixture tool, not a general PDF library.

Typical use::

    from scripts.example_pdfs.writer import PDFBuilder

    pdf = PDFBuilder(version="1.7")
    font = pdf.add("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    content = pdf.add_stream("", b"BT /F1 12 Tf 72 700 Td (Hello) Tj ET", flate=True)
    page = pdf.reserve()
    pages = pdf.reserve()
    pdf.set(page, "<< /Type /Page /Parent %d 0 R /MediaBox [0 0 612 792] "
                  "/Resources << /Font << /F1 %d 0 R >> >> /Contents %d 0 R >>"
                  % (pages, font, content))
    pdf.set(pages, "<< /Type /Pages /Kids [%d 0 R] /Count 1 >>" % page)
    catalog = pdf.add("<< /Type /Catalog /Pages %d 0 R >>" % pages)
    data = pdf.build(root=catalog)

Bodies may be ``str`` (encoded as latin-1) or ``bytes``.
"""
import hashlib
import zlib
from collections import OrderedDict


def _b(value):
    return value if isinstance(value, bytes) else value.encode("latin-1")


def flate(data):
    """Deterministic zlib compression."""
    return zlib.compress(data, 9)


class PDFBuilder(object):
    def __init__(self, version="1.7", binary_comment=True):
        self.version = version
        self.binary_comment = binary_comment
        self._bodies = OrderedDict()   # number -> bytes (non-stream objects)
        self._streams = OrderedDict()  # number -> (dict_entries bytes, data bytes)
        self._next = 1

    # -- object creation -------------------------------------------------
    def reserve(self):
        """Allocate an object number to be filled in later with ``set``."""
        number = self._next
        self._next += 1
        return number

    def set(self, number, body):
        self._bodies[number] = _b(body)
        return number

    def add(self, body):
        return self.set(self.reserve(), body)

    def add_stream(self, entries, data, flate_data=False, number=None):
        """Add a stream object.

        ``entries`` is the dictionary text without the surrounding ``<< >>``
        and without ``/Length`` (for example ``"/Type /XObject /Subtype /Form"``).
        With ``flate_data=True`` the data is compressed and ``/Filter
        /FlateDecode`` is added; otherwise ``data`` is stored as given (put any
        ``/Filter`` for pre-encoded data in ``entries``).
        """
        number = self.reserve() if number is None else number
        data = _b(data)
        entries = _b(entries)
        if flate_data:
            data = flate(data)
            entries = entries + b" /Filter /FlateDecode"
        self._streams[number] = (entries.strip(), data)
        return number

    # -- serialisation ---------------------------------------------------
    def _stream_bytes(self, entries, data, extra=b""):
        head = b"<< " + entries + b" " + extra + b"/Length " + str(len(data)).encode() + b" >>"
        return head + b"\nstream\n" + data + b"\nendstream"

    def _file_id(self, payload):
        digest = hashlib.md5(payload).hexdigest().encode()
        return b"[<" + digest + b"> <" + digest + b">]"

    def build(self, root, info=None, xref="table", object_streams=False,
              trailer_extra=b"", file_id=True):
        """Serialise the document.

        ``xref``: ``"table"`` (classic) or ``"stream"`` (cross-reference stream).
        ``object_streams``: with ``xref="stream"``, pack plain (non-stream)
        objects into object streams (the root and info objects included).
        ``trailer_extra``: raw bytes added to the trailer dictionary, e.g.
        ``b"/Encrypt 9 0 R"``.
        Encrypted files are built in the generator module itself (encrypt the
        stream data and strings before ``add_stream``/``add`` and pass the
        ``/Encrypt`` reference through ``trailer_extra``).
        """
        if object_streams and xref != "stream":
            raise ValueError("object streams require xref='stream'")
        out = bytearray(b"%PDF-" + _b(self.version) + b"\n")
        if self.binary_comment:
            out += b"%\xe2\xe3\xcf\xd3\n"

        offsets = {}      # number -> offset (type 1)
        compressed = {}   # number -> (objstm number, index)

        plain = [n for n in self._bodies]
        packed = []
        if object_streams:
            packed = list(plain)
            plain = []

        def emit(number, body):
            offsets[number] = len(out)
            out.extend(str(number).encode() + b" 0 obj\n" + body + b"\nendobj\n")

        all_numbers = sorted(set(self._bodies) | set(self._streams))
        for number in all_numbers:
            if number in self._streams:
                entries, data = self._streams[number]
                emit(number, self._stream_bytes(entries, data))
            elif number in plain:
                emit(number, self._bodies[number])

        next_number = self._next
        if object_streams and packed:
            chunk = 100
            for start in range(0, len(packed), chunk):
                group = packed[start:start + chunk]
                header = bytearray()
                body = bytearray()
                for index, number in enumerate(group):
                    header += str(number).encode() + b" " + str(len(body)).encode() + b" "
                    body += self._bodies[number] + b"\n"
                    compressed[number] = (next_number, index)
                first = len(header)
                data = flate(bytes(header) + bytes(body))
                entries = (b"/Type /ObjStm /N " + str(len(group)).encode() +
                           b" /First " + str(first).encode() + b" /Filter /FlateDecode")
                emit(next_number, self._stream_bytes(entries, data))
                next_number += 1

        id_part = b""
        if file_id:
            id_part = b"/ID " + self._file_id(bytes(out)) + b" "
        info_part = b"/Info %d 0 R " % info if info else b""
        trailer_core = (b"/Root %d 0 R " % root) + info_part + id_part + _b(trailer_extra)

        if xref == "table":
            size = max(offsets) + 1
            start = len(out)
            out += b"xref\n0 " + str(size).encode() + b"\n"
            out += b"0000000000 65535 f \n"
            for number in range(1, size):
                if number in offsets:
                    out += b"%010d 00000 n \n" % offsets[number]
                else:
                    out += b"0000000000 00000 f \n"
            out += (b"trailer\n<< /Size " + str(size).encode() + b" " +
                    trailer_core + b">>\nstartxref\n" + str(start).encode() + b"\n%%EOF\n")
            return bytes(out)

        # cross-reference stream
        xref_number = next_number
        size = xref_number + 1
        start = len(out)
        offsets[xref_number] = start
        rows = bytearray()
        for number in range(size):
            if number == 0:
                rows += b"\x00" + (0).to_bytes(4, "big") + (0xFFFF).to_bytes(2, "big")
            elif number in compressed:
                holder, index = compressed[number]
                rows += b"\x02" + holder.to_bytes(4, "big") + index.to_bytes(2, "big")
            elif number in offsets:
                rows += b"\x01" + offsets[number].to_bytes(4, "big") + (0).to_bytes(2, "big")
            else:
                rows += b"\x00" + (0).to_bytes(4, "big") + (0).to_bytes(2, "big")
        entries = (b"/Type /XRef /Size " + str(size).encode() + b" /W [1 4 2] " +
                   trailer_core + b"/Filter /FlateDecode")
        data = flate(bytes(rows))
        emit(xref_number, self._stream_bytes(entries.strip(), data))
        out += b"startxref\n" + str(start).encode() + b"\n%%EOF\n"
        return bytes(out)
