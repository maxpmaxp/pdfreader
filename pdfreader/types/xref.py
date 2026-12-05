import logging
log = logging.getLogger(__name__)

from collections import OrderedDict

from ..exceptions import FilterException, ParseException

MAX_GEN = 65535

TYPE_FREE = 0
TYPE_IN_USE = 1
TYPE_COMPRESSED = 2
KNOWN_TYPES = (TYPE_COMPRESSED, TYPE_IN_USE, TYPE_FREE)


class BaseXrefEntry(object):

    __slots__ = ('number', 'generation', 'type', '__dict__', '__weakref__')

    def __init__(self, number, generation=0, typ=None):
        assert isinstance(number, int) and number >= 0
        assert isinstance(generation, int) and generation >= 0

        if generation > MAX_GEN:
            log.warning("Incorrect generation {} for entry {}".format(generation, number))

        self.number = number
        self.generation = generation
        self.type = typ

    @property
    def is_in_use(self):
        return self.type == TYPE_IN_USE

    @property
    def is_free(self):
        return self.type == TYPE_FREE

    @property
    def is_compressed(self):
        return self.type == TYPE_COMPRESSED

    @property
    def is_unknown(self):
        return self.type not in KNOWN_TYPES


class XRefEntry(BaseXrefEntry):
    """ Regular Xref entry. Simple trailer table entry.
        No compressed objects support
    """
    __slots__ = ('offset',)

    def __init__(self, offset, number, generation, typ):
        if not (isinstance(offset, int) and offset >=0):
            raise AssertionError
        self.offset = offset
        if typ == 'n':
            typ = TYPE_IN_USE
        elif typ == 'f':
            typ = TYPE_FREE
        super(XRefEntry, self).__init__(number, generation, typ)

    def __repr__(self):
        return "<XRefEntry:number={s.number},generation={s.generation},offset={s.offset},type={s.type}>".format(s=self)


class CompressedObjEntry(BaseXrefEntry):
    """ Entry in compressed objects
        Generation is always 0 for compressed objects.
    """
    __slots__ = ('index', 'object_stream_number', 'objstm_number')

    def __init__(self, number, index, object_stream_number=None):
        if not (isinstance(index, int) and index >= 0):
            raise AssertionError
        self.index = index
        self.object_stream_number = number if object_stream_number is None else object_stream_number
        if not (isinstance(self.object_stream_number, int) and self.object_stream_number >= 0):
            raise AssertionError
        self.objstm_number = self.object_stream_number
        super(CompressedObjEntry, self).__init__(number, typ=TYPE_COMPRESSED)

    def __repr__(self):
        return "<XRefEntry(compressed):number={s.number},object_stream_number={s.object_stream_number}," \
               "generation={s.generation},index={s.index},type={s.type}>"\
            .format(s=self)


class XRef(object):
    """ xref - Cross reference entry """

    def __init__(self):
        # According to the specification free objexts must be implemented as a linked list
        # But we don't care about that as we don't want to update PDFs. Just read.
        self.free = OrderedDict()
        self.in_use = OrderedDict()
        self.compressed = OrderedDict()
        self.unknown = OrderedDict()

    def __len__(self):
        return len(self.free) + len(self.in_use) + len(self.compressed) + len(self.unknown)

    def add_entry(self, entry):
        if entry.is_compressed:
            self.compressed[entry.number] = entry
        elif entry.is_free:
            self.free[entry.number] = entry
        elif entry.is_in_use:
            self.in_use[entry.number] = entry
        else:
            self.unknown[entry.number] = entry

    def add_parsed_entry(self, number, offset, generation, typ):
        if not (isinstance(number, int) and number >= 0):
            raise AssertionError
        if not (isinstance(offset, int) and offset >= 0):
            raise AssertionError
        if not (isinstance(generation, int) and generation >= 0):
            raise AssertionError
        if generation > MAX_GEN:
            log.warning(
                "Incorrect generation {} for entry {}".format(generation, number)
            )
        if typ == 'n':
            typ = TYPE_IN_USE
        elif typ == 'f':
            typ = TYPE_FREE
        entry = XRefEntry.__new__(XRefEntry)
        entry.number = number
        entry.offset = offset
        entry.generation = generation
        entry.type = typ
        if typ == TYPE_IN_USE:
            self.in_use[number] = entry
        else:
            self.free[number] = entry

    def merge(self, other):
        for xre in other.free.values():
            self.add_entry(xre)
        for xre in other.in_use.values():
            self.add_entry(xre)
        for xre in other.compressed.values():
            self.add_entry(xre)
        for xre in other.unknown.values():
            self.add_entry(xre)

    @classmethod
    def build_lookup(cls, xrefs):
        """Build a newest-revision-wins object-number lookup.

        When one revision lists a number more than once (a damaged table),
        an entry that locates the object (in use, or compressed) wins over a
        free entry: the free row cannot be checked, the object can.
        """
        lookup = {}
        for xref in xrefs:
            revision = {}
            for entries in (xref.in_use, xref.compressed, xref.free, xref.unknown):
                for number, entry in entries.items():
                    if number not in revision:
                        revision[number] = entry
            for number, entry in revision.items():
                if number not in lookup:
                    lookup[number] = entry
                else:
                    lookup[number]._shadows_older_revision = True
        return lookup

    def __repr__(self):
        return "<XRef:free={},in_use={},compressed={}>".format(len(self.free), len(self.in_use), len(self.compressed))

    @classmethod
    def from_stream(cls, stream):
        try:
            return cls._from_stream(stream)
        except FilterException:
            raise
        except ParseException:
            raise
        except (AssertionError, IndexError, KeyError, TypeError, ValueError) as error:
            raise ParseException(
                "The PDF cross-reference stream is invalid.",
                recovery_action="repair the cross-reference stream or use another PDF",
            ) from error

    @classmethod
    def _from_stream(cls, stream):
        self = cls()
        self.compressed = {}
        self._stream = stream # Just for debugging, normally we don't need this.

        ranges = stream.get("Index") or [0, stream["Size"]]
        if len(ranges) % 2:
            raise ValueError("XRef stream Index must contain object/count pairs")
        colsizes = stream["W"]
        if len(colsizes) != 3 or any(size < 0 for size in colsizes):
            raise ValueError("XRef stream W must contain three non-negative widths")
        colsoffsets = [0, colsizes[0], colsizes[0] + colsizes[1]]
        rowsize = sum(colsizes)
        if rowsize == 0:
            raise ValueError("XRef stream rows cannot be empty")
        data = stream.filtered

        data_offset = 0
        for range_offset in range(0, len(ranges), 2):
            first_object, n_entries = ranges[range_offset:range_offset + 2]
            for objnum in range(first_object, first_object + n_entries):
                row = data[data_offset:data_offset + rowsize]
                data_offset += rowsize
                if len(row) != rowsize:
                    log.warning("Truncated xref stream row for object {}".format(objnum))
                    return self

                cols, entry = [], None
                for j in range(3):
                    if colsizes[j] == 0:
                        v = 1 if j == 0 else 0
                    else:
                        b = colsoffsets[j]
                        e = b + colsizes[j]
                        v = int.from_bytes(row[b:e], "big")
                    cols.append(v)

                if cols[0] == 0:
                    entry = XRefEntry(number=objnum, generation=cols[2], offset=cols[1], typ=TYPE_FREE)
                elif cols[0] == 1:
                    entry = XRefEntry(number=objnum, generation=cols[2], offset=cols[1], typ=TYPE_IN_USE)
                elif cols[0] == 2:
                    entry = CompressedObjEntry(
                        number=objnum,
                        index=cols[2],
                        object_stream_number=cols[1],
                    )
                else:
                    log.debug("Undefined xref col type (index 0): {}".format(cols))
                    entry = BaseXrefEntry(number=objnum, generation=cols[2], typ=cols[0])

                if entry is not None:
                    self.add_entry(entry)

        return self
