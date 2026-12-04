"""Deterministic writer for linearized PDFs with cross-reference and object streams.

Standard library only (it reuses ``flate`` from the shared writer module).
It lays a document out the way a "fast web view" producer does:

* the linearization parameter dictionary is the first object;
* the first-page cross-reference stream follows it and carries ``/Prev``
  pointing at the main cross-reference stream;
* then the catalog, the page tree root, the primary hint stream, the first
  page's objects (page object first) and the objects shared by several pages;
* the remaining pages follow, one section per page;
* the main cross-reference stream is the last object and the final
  ``startxref`` points at the first-page cross-reference stream.

Objects are declared with symbolic names and referenced as ``@name@ 0 R``;
numbers are assigned at serialisation time so that the first-page section
owns the highest object numbers (``Index [K n]`` in its cross-reference
stream) and everything else owns ``0..K-1``, exactly like real linearized
files. Plain, non-stream objects may be packed into object streams.

All offset-dependent fields (linearization dictionary, hint stream,
first-page cross-reference stream) have a fixed serialised width, so the
layout is computed in one pass and the three objects are rebuilt with the real
values without moving anything.
"""
import hashlib
import re
import struct
import zlib

from .writer import flate

_REF = re.compile(rb"@([A-Za-z0-9_]+)@")
_W = (1, 3, 1)          # cross-reference stream field widths
_COLUMNS = sum(_W)      # PNG predictor columns


def _b(value):
    return value if isinstance(value, bytes) else value.encode("latin-1")


def ref(name):
    """Indirect reference placeholder, resolved when numbers are assigned."""
    return "@%s@ 0 R" % name


class Obj(object):
    def __init__(self, name, body=None, entries=None, data=None, flate_data=False,
                 packed_in=None):
        self.name = name
        self.body = body            # bytes for plain objects
        self.entries = entries      # bytes for stream dictionary entries
        self.data = data
        self.flate_data = flate_data
        self.packed_in = packed_in
        self.number = None
        self.offset = None
        self.holder = None          # (holder name, index) when packed
        self.length = 0             # serialised length when emitted


class PNGUp(object):
    """PNG 'Up' predictor (Predictor 12) encoder."""

    @staticmethod
    def encode(rows, columns):
        out = bytearray()
        previous = bytes(columns)
        for start in range(0, len(rows), columns):
            row = rows[start:start + columns]
            out.append(2)
            out += bytes((a - b) & 0xFF for a, b in zip(row, previous))
            previous = row
        return bytes(out)


class BitWriter(object):
    def __init__(self):
        self.out = bytearray()
        self.acc = 0
        self.bits = 0

    def put(self, value, width):
        for shift in range(width - 1, -1, -1):
            self.acc = (self.acc << 1) | ((value >> shift) & 1)
            self.bits += 1
            if self.bits == 8:
                self.out.append(self.acc)
                self.acc = 0
                self.bits = 0

    def align(self):
        while self.bits:
            self.put(0, 1)

    def bytes(self):
        self.align()
        return bytes(self.out)


class LinearizedDocument(object):
    """Collects objects, then serialises them as a linearized file."""

    def __init__(self, version="1.7"):
        self.version = version
        self.objs = {}              # name -> Obj
        self.members = {}           # holder name -> [packed Obj]
        self._by_number = {}

    # -- declaration -----------------------------------------------------
    def _register(self, obj):
        if obj.name in self.objs:
            raise ValueError("duplicate object name " + obj.name)
        self.objs[obj.name] = obj
        return obj.name

    def add(self, name, body, packed_in=None):
        """Plain object; ``packed_in`` names the object stream that holds it."""
        obj = Obj(name, body=_b(body), packed_in=packed_in)
        if packed_in:
            self.members.setdefault(packed_in, []).append(obj)
            obj.holder = (packed_in, len(self.members[packed_in]) - 1)
        return self._register(obj)

    def add_stream(self, name, entries, data, flate_data=True):
        return self._register(Obj(name, entries=_b(entries), data=_b(data),
                                  flate_data=flate_data))

    def add_objstm(self, name):
        """Declare an object stream; fill it with ``add(..., packed_in=name)``."""
        return self._register(Obj(name, entries=b"", data=b""))

    # -- rendering -------------------------------------------------------
    def _resolve(self, blob):
        return _REF.sub(lambda m: str(self.objs[m.group(1).decode()].number).encode(),
                        blob)

    def _stream_bytes(self, number, entries, data):
        head = b"<< " + entries + b" /Length " + str(len(data)).encode() + b" >>"
        return (str(number).encode() + b" 0 obj\n" + head + b"\nstream\n" + data +
                b"\nendstream\nendobj\n")

    def _plain_bytes(self, number, body):
        return str(number).encode() + b" 0 obj\n" + body + b"\nendobj\n"

    def _render(self, obj):
        if obj.name in self.members:
            return self._render_holder(obj)
        if obj.body is not None:
            return self._plain_bytes(obj.number, self._resolve(obj.body))
        data = obj.data
        entries = self._resolve(obj.entries)
        if obj.flate_data:
            data = flate(data)
            entries += b" /Filter /FlateDecode"
        return self._stream_bytes(obj.number, entries.strip(), data)

    def _render_holder(self, holder):
        header = bytearray()
        body = bytearray()
        for member in self.members[holder.name]:
            header += str(member.number).encode() + b" " + str(len(body)).encode() + b" "
            body += self._resolve(member.body) + b"\n"
        entries = (b"/Type /ObjStm /N " + str(len(self.members[holder.name])).encode() +
                   b" /First " + str(len(header)).encode() + b" /Filter /FlateDecode")
        return self._stream_bytes(holder.number, entries, flate(bytes(header) + bytes(body)))

    # -- layout ----------------------------------------------------------
    def build(self, pages, shared, catalog_names, root, info, doc_names, file_id_seed,
              shared_refs, content_names):
        """Serialise the document.

        ``pages``: one list of object names per page, physical order, the page
        object first; the first entry is the first page's section.
        ``shared``: groups (lists of plain object names) placed after the first
        page's objects and described by the shared-object hint table.
        ``catalog_names``: catalog and page-tree root, placed right after the
        first-page cross-reference stream. ``doc_names``: remaining
        document-level objects, placed after the last page.
        ``shared_refs``: per page, indices into ``shared``.
        ``content_names``: per page, the name of its content stream.
        Packed members are listed by name in the groups; their object stream
        is emitted at the position of its first member.
        """
        for name in ("lin", "xref1", "hint", "xref2"):
            self.objs[name] = Obj(name, entries=b"", data=b"")

        def physical(names):
            out, seen = [], set()
            for name in names:
                obj = self.objs[name]
                if obj.holder:
                    if obj.holder[0] not in seen:
                        seen.add(obj.holder[0])
                        out.append(obj.holder[0])
                else:
                    out.append(name)
            return out

        first_page = physical(pages[0])
        shared_flat = [n for group in shared for n in group]
        first_section = (["lin", "xref1"] + physical(catalog_names) + ["hint"] +
                         first_page + physical(shared_flat))
        rest_pages = [physical(p) for p in pages[1:]]
        rest_section = [n for p in rest_pages for n in p] + physical(doc_names) + ["xref2"]

        def with_members(names):
            out = []
            for name in names:
                out.append(name)
                out.extend(m.name for m in self.members.get(name, ()))
            return out

        number = 1
        for name in with_members(rest_section):
            self.objs[name].number = number
            number += 1
        self.first_start = number
        for name in with_members(first_section):
            self.objs[name].number = number
            number += 1
        self.total = number
        self._by_number = dict((o.number, o) for o in self.objs.values())

        self._root, self._info = root, info
        digest = hashlib.md5(file_id_seed).hexdigest().encode()
        self._id = b"/ID [<" + digest + b"> <" + digest + b">]"
        self._hint_args = (pages, shared, shared_refs, content_names)
        header = b"%PDF-" + _b(self.version) + b"\n%\xe2\xe3\xcf\xd3\n"

        def layout(overrides):
            chunks, offset = [], len(header)
            for name in first_section + rest_section[:-1]:
                blob = overrides.get(name)
                if blob is None:
                    blob = self._render(self.objs[name])
                obj = self.objs[name]
                obj.offset, obj.length = offset, len(blob)
                chunks.append(blob)
                offset += len(blob)
            return chunks, offset

        count = len(pages)
        placeholders = {
            "lin": self._lin_bytes(0, 0, 0, 0, 0, 0, count),
            "hint": self._hint_bytes(zero=True),
            "xref1": self._xref1_bytes(0, zero=True),
        }
        chunks, end = layout(placeholders)
        main_offset = end + 1
        xref2 = self._xref2_bytes(main_offset)
        tail = b"startxref\n" + str(self.objs["xref1"].offset).encode() + b"\n%%EOF\n"
        total = main_offset + len(xref2) + len(tail)
        page_one = self.objs[pages[0][0]]
        first_end = self.objs[rest_pages[0][0]].offset
        real = {
            "lin": self._lin_bytes(total, self.objs["hint"].offset, self.objs["hint"].length,
                                   page_one.number, first_end, end, count),
            "hint": self._hint_bytes(),
            "xref1": self._xref1_bytes(main_offset),
        }
        for key in real:
            assert len(real[key]) == len(placeholders[key]), key + " width changed"
        chunks, end2 = layout(real)
        assert end2 == end
        out = bytearray(header)
        for blob in chunks:
            out += blob
        out += b"\n"                      # /T points here, /Prev one byte later
        assert len(out) == main_offset
        out += xref2 + tail
        assert len(out) == total, (len(out), total)
        return bytes(out)

    # -- the offset-dependent objects ----------------------------------
    def _lin_bytes(self, length, hint_offset, hint_length, first_page_obj, first_end,
                   t_value, pages):
        body = (b"<< /Linearized 1 /L %-10d /H [ %-10d %-10d ] /O %-6d /E %-10d "
                b"/N %-6d /T %-10d >>" % (length, hint_offset, hint_length,
                                          first_page_obj, first_end, pages, t_value))
        return self._plain_bytes(self.objs["lin"].number, body)

    def _entry_rows(self, numbers, zero=False):
        rows = bytearray()
        for number in numbers:
            if number == 0:
                rows += b"\x00\x00\x00\x00\xff"
                continue
            obj = self._by_number[number]
            if obj.holder:
                holder = self.objs[obj.holder[0]]
                rows += b"\x02" + holder.number.to_bytes(3, "big") + bytes([obj.holder[1]])
            else:
                offset = 0 if zero else obj.offset
                rows += b"\x01" + offset.to_bytes(3, "big") + b"\x00"
        return bytes(rows)

    def _trailer(self):
        return (b"/Root %d 0 R /Info %d 0 R %s" % (
            self.objs[self._root].number, self.objs[self._info].number, self._id))

    def _xref1_bytes(self, prev_offset, zero=False):
        numbers = list(range(self.first_start, self.total))
        rows = PNGUp.encode(self._entry_rows(numbers, zero), _COLUMNS)
        stored = zlib.compressobj(0)               # stored blocks: fixed length
        data = stored.compress(rows) + stored.flush()
        entries = (b"/Type /XRef /Size %d /Index [%d %d] /W [1 3 1] %s /Prev %-10d "
                   b"/Filter /FlateDecode /DecodeParms << /Columns %d /Predictor 12 >>" % (
                       self.total, self.first_start, len(numbers), self._trailer(),
                       prev_offset, _COLUMNS))
        return self._stream_bytes(self.objs["xref1"].number, entries, data)

    def _xref2_bytes(self, own_offset):
        self.objs["xref2"].offset = own_offset
        numbers = list(range(0, self.first_start))
        data = flate(PNGUp.encode(self._entry_rows(numbers), _COLUMNS))
        entries = (b"/Type /XRef /Size %d /W [1 3 1] %s /Filter /FlateDecode "
                   b"/DecodeParms << /Columns %d /Predictor 12 >>" % (
                       self.first_start, self._trailer(), _COLUMNS))
        return self._stream_bytes(self.objs["xref2"].number, entries, data)

    def _hint_bytes(self, zero=False):
        """Primary hint stream: page offset table followed by shared object table."""
        pages, shared, shared_refs, content_names = self._hint_args
        objs = self.objs

        def off(name):
            return 0 if zero else objs[name].offset

        def size(names):
            if zero:
                return 0
            return sum(objs[n].length for n in set(self._holder_of(n) for n in names))

        counts, lengths, c_off, c_len = [], [], [], []
        for index, group in enumerate(pages):
            holders = set(self._holder_of(n) for n in group if objs[n].holder)
            counts.append(len(group) + len(holders))
            lengths.append(size(group))
            content = objs[content_names[index]]
            c_off.append(0 if zero else content.offset - objs[group[0]].offset)
            c_len.append(0 if zero else content.length)
        mins = (min(counts), min(lengths), min(c_off), min(c_len))
        bw = BitWriter()
        for value, width in (
            (mins[0], 32), (off(pages[0][0]), 32), (16, 16), (mins[1], 32), (24, 16),
            (mins[2], 32), (24, 16), (mins[3], 32), (24, 16), (8, 16), (8, 16),
            (0, 16), (1, 16),
        ):
            bw.put(value, width)
        for c in counts:
            bw.put(c - mins[0], 16)
        bw.align()
        for l in lengths:
            bw.put(l - mins[1], 24)
        bw.align()
        for refs in shared_refs:
            bw.put(len(refs), 8)
        bw.align()
        for refs in shared_refs:
            for ident in refs:
                bw.put(ident, 8)
        bw.align()
        for c in c_off:
            bw.put(c - mins[2], 24)
        bw.align()
        for c in c_len:
            bw.put(c - mins[3], 24)
        bw.align()
        page_table = bw.bytes()

        group_sizes = [size(g) for g in shared]
        min_group = min(group_sizes)
        sh = BitWriter()
        first = shared[0][0]
        for value, width in (
            (objs[first].number, 32), (off(first), 32), (len(shared), 32),
            (len(shared), 32), (0, 16), (min_group, 32), (24, 16),
        ):
            sh.put(value, width)
        for g in group_sizes:
            sh.put(g - min_group, 24)
        sh.align()
        for unused in shared:
            sh.put(0, 1)        # no MD5 signature
        sh.align()
        data = page_table + sh.bytes()
        return self._stream_bytes(objs["hint"].number, b"/S %d" % len(page_table), data)

    def _holder_of(self, name):
        obj = self.objs[name]
        return obj.holder[0] if obj.holder else name
