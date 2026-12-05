import logging
log = logging.getLogger(__name__)

from decimal import Decimal

from ..constants import DEFAULT_ENCODING
from ..exceptions import FilterException, InvalidFilterError
from ..filters import apply_filter
from ..utils import cached_property


null = None
Boolean = bool
Integer = int
Real = Decimal
Array = list
Dictionary = dict


class String(bytes):
    """ A string object shall consist of a series of zero or more bytes """


class Name(str):
    """ Name type: /SomeName """


class HexString(str):
    """ Hexadecimal string: <AF20FA> """

    @property
    def as_int(self):
        return int(self, 16)

    def to_string(self):
        return self.to_bytes().decode(DEFAULT_ENCODING)

    def to_bytes(self):
        return bytes.fromhex(self)


def apply_filter_multi(filters, binary, params):
    if not filters:
        return binary

    if isinstance(filters, Array):
        farr = filters
    elif isinstance(filters, Name):
        farr = Array()
        farr.append(filters)
    else:
        raise InvalidFilterError(
            "PDF stream filter definition has an unsupported type.",
            recovery_action="repair the stream filter definition",
        )

    filters_applied = []
    for index, fname in enumerate(farr):
        if isinstance(params, Array):
            filter_params = params[index] if index < len(params) else None
        else:
            filter_params = params
        try:
            binary = apply_filter(fname, binary, filter_params)
            filters_applied.append(fname)
        except FilterException:
            log.exception("Partially decoded. Filters applied: {}".format(filters_applied))
            raise

    return binary


_DECLARED_FROM_DICTIONARY = object()
_STREAM_INTERNALS = frozenset(('dictionary', 'stream', 'declared_length', 'doc', '_cache'))


class Stream(object):
    """ binary stream: dictionary and binary data
        common keys:
        Length - integer (required)
        Filter - name or array
        DecodeParms - dict or array
        F - file specification

    Besides the dictionary entries, a stream exposes two read-only facts about its length:

    ``declared_length``
        What the file declared as ``/Length``: an integer, an
        :class:`~pdfreader.types.native.IndirectReference`, any other object the file
        put there, or ``None`` when the entry was missing. It never changes after parsing.

    ``length``
        The effective length of the data, ``len(stream.stream)``.

    ``/Length`` is only a hint, see :ref:`malformed-stream-lengths`. The dictionary entry
    ``stream['Length']`` is an integer whenever the declared value was an integer or a
    reference to an integer object, and is filled in with the data length when it was missing.
    It keeps what the file declared otherwise.
    """

    def __init__(self, info_dict, binary_stream, declared_length=_DECLARED_FROM_DICTIONARY):
        if not isinstance(info_dict, Dictionary):
            raise AssertionError
        if not isinstance(binary_stream, bytes):
            raise AssertionError

        if "Length" not in info_dict:
            raise KeyError("Missing stream length")

        declared = info_dict["Length"]
        if not (isinstance(declared, int) and declared == len(binary_stream)):
            log.debug("Inconsistent stream: defined length {}, real length {}"
                      .format(declared if isinstance(declared, int) else type(declared).__name__,
                              len(binary_stream)))

        self.dictionary = info_dict
        self.stream = binary_stream
        self.declared_length = declared if declared_length is _DECLARED_FROM_DICTIONARY else declared_length

    @property
    def length(self):
        """ :return: int, effective length of the data (``len(stream)``) """
        return len(self.stream)

    def __getitem__(self, item):
        return self.dictionary.__getitem__(item)

    def get(self, item, default=None):
        return self.dictionary.get(item, default)

    def __len__(self):
        return len(self.stream)

    def __repr__(self):
        data = self.stream
        if len(data) > 25:
            data = (self.stream[:25] + b' ...')
        length = self.dictionary["Length"]
        if not isinstance(length, int):
            length = len(self.stream)  # /Length kept the declared reference
        return "<Stream:len={},data={}>".format(length, repr(data))

    def type(self):
        return self.get('Type')

    @cached_property
    def filtered(self):
        """ :return: bytes, decoded image stream as it defined by image properties """
        filters, params = self._filter_entries()
        return apply_filter_multi(filters, self.stream, params)

    def _filter_entries(self):
        """ :return: /Filter and /DecodeParms as they are stored in the dictionary.
            Stream-based document objects override it to resolve indirect references. """
        return self.get('Filter'), self.dictionary.get("DecodeParms")

    def __eq__(self, other):
        if not isinstance(other, Stream):
            return NotImplemented
        return self.dictionary == other.dictionary and self.stream == other.stream

    __hash__ = None  # mutable

    @classmethod
    def from_stream(cls, other):
        return cls(other.dictionary, other.stream, other.declared_length)

    def __getattr__(self, item):
        # Only dictionary keys are attributes: dunder names (copy, pickle and other
        # protocols probe for them) and the internals of an object that is not
        # initialised yet (``__new__`` without ``__init__``) are not.
        if item.startswith('__') or item in _STREAM_INTERNALS:
            raise AttributeError(item)
        return self.dictionary.get(item)


class Comment(str):
    """ % Some PDF Comment """


class IndirectReference(object):
    def __init__(self, number, generation):
        """ 10 0 R """
        if not isinstance(number, int):
            raise AssertionError
        if not (isinstance(generation, int) and generation >= 0):
            raise AssertionError

        self.num = number
        self.gen = generation

    def __repr__(self):
        return "<IndirectReference:n={self.num},g={self.gen}>".format(self=self)

    def __eq__(self, other):
        if not isinstance(other, (IndirectReference, IndirectObject)):
            return NotImplemented
        return self.num == other.num and self.gen == other.gen

    def __hash__(self):
        return hash((self.num, self.gen))


class IndirectObject(object):
    """ 10 0 obj
        ....
        endobj
    """
    def __init__(self, number, generation, value):
        if not isinstance(number, int):
            raise AssertionError
        if not (isinstance(generation, int) and generation >= 0):
            raise AssertionError
        if not isinstance(value,
                          (type(null), Boolean, Integer, Real, Array, Dictionary, String, Name, HexString, Stream,
                           IndirectReference)):
            raise AssertionError
        self.num = number
        self.gen = generation
        self.val = value

    @property
    def id(self):
        return self.num, self.gen

    def __repr__(self):
        return "<IndirectObject:n={self.num},g={self.gen},v={val}>".format(self=self, val=repr(self.val))

    def __eq__(self, other):
        if not isinstance(other, (IndirectReference, IndirectObject)):
            return NotImplemented
        return self.num == other.num and self.gen == other.gen

    def __hash__(self):
        return hash((self.num, self.gen))


PDF_TYPES = (type(null), IndirectReference, IndirectObject, Comment, Stream, Dictionary, Integer, Real, Boolean, Array,
             String, HexString, Name)

ATOMIC_TYPES = (Integer, Real, Boolean, String, HexString, Name, type(null))


is_atomic = lambda obj: isinstance(obj, (ATOMIC_TYPES))


class Token(str):
    """ That's not a PDF type itself. We used it to reflect other than PDF types tokens.
        For example: * CMap - def, findresource, begin
                     * Content stream operators
    """
    pass


if __name__ == "__main__":
    import doctest
    doctest.testmod()
