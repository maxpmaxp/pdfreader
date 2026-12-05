from bisect import bisect_right

from .constants import PS_CHARNAMES
from .native import HexString

_REPLACEMENT_CHARACTER = "\ufffd"

# Largest number of codes ``CodespaceRanges.as_list`` builds.
MAX_LISTED_CODES = 1 << 20


def _utf16_units(hex_code: str):
    """Split a hexadecimal ``ToUnicode`` destination into UTF-16 code units.

    >>> _utf16_units("D835DC00")
    [55349, 56320]
    >>> _utf16_units("0041")
    [65]
    >>> _utf16_units("41")
    [65]
    """
    return [int(hex_code[i:i + 4], 16) for i in range(0, len(hex_code), 4)]


def _utf16_to_str(units):
    """Decode a list of UTF-16 code units into a string.

    Surrogate pairs give one character. A surrogate that is not part of a
    pair cannot be represented in text, so it gives U+FFFD.

    >>> _utf16_to_str([0xD83D, 0xDE00]) == "\U0001F600"
    True
    >>> _utf16_to_str([0x66, 0x69])
    'fi'
    >>> _utf16_to_str([0xD83D, 0x41]) == "\ufffdA"
    True
    >>> _utf16_to_str([0xDE00]) == "\ufffd"
    True
    """
    result = []
    i = 0
    count = len(units)
    while i < count:
        unit = units[i]
        i += 1
        if 0xD800 <= unit <= 0xDBFF and i < count and 0xDC00 <= units[i] <= 0xDFFF:
            unit = 0x10000 + ((unit - 0xD800) << 10) + (units[i] - 0xDC00)
            i += 1
            result.append(chr(unit))
        elif 0xD800 <= unit <= 0xDFFF:
            result.append(_REPLACEMENT_CHARACTER)
        else:
            result.append(chr(unit))
    return "".join(result)


class Range(object):

    def __init__(self, begin: str, end: str):
        if len(begin) != len(end):
            raise ValueError(
                "Range bounds have different lengths: {!r} and {!r}".format(str(begin), str(end)))
        begin = HexString(begin)
        end = HexString(end)
        self.int_begin = begin.as_int
        self.int_end = end.as_int
        if self.int_begin > self.int_end:
            raise ValueError(begin)
        self.begin = begin.upper()
        self.end = end.upper()
        self.size = len(self.begin)

    def match_size(self, item: str):
        return len(item) == len(self.begin)

    def __contains__(self, item: HexString):
        """
        >>> HexString("0a") in Range("0A", "0F")
        True
        >>> HexString("0B") in Range("0A", "0F")
        True
        >>> HexString("00A") in Range("0A", "0F")
        False
        >>> HexString("10") in Range("0A", "0F")
        False
        >>> HexString("0a") in Range("000a", "000f")
        False
        >>> HexString("000C") in Range("000a", "000f")
        True
        >>> "ZZ" in Range("0A", "0F")
        False
        >>> Range("000f", "000a")
        Traceback (most recent call last):
        ...
        ValueError: 000f
        >>> Range("00", "000a")
        Traceback (most recent call last):
        ...
        ValueError: Range bounds have different lengths: '00' and '000a'
        """
        if len(item) != self.size:
            return False
        try:
            return self.int_begin <= HexString(item).as_int <= self.int_end
        except ValueError:
            # not a hexadecimal number: it is simply not in the range
            return False

    def __repr__(self):
        return "<Range:{self.begin}-{self.end}>".format(self=self)

    def __len__(self):
        """
        >>> len(Range("00", "00"))
        1
        >>> len(Range("0000", "00ff"))
        256
        """
        return self.int_end - self.int_begin + 1

    def __iter__(self):
        """
        >>> [v for v in Range("09", "0f")]
        ['09', '0A', '0B', '0C', '0D', '0E', '0F']
        """
        for i in range(self.int_begin, self.int_end+1):
            yield hex(i)[2:].upper().zfill(self.size)


class MapRange(Range):

    def __init__(self, begin: str, end: str, map_to_start: [int,str]):
        super(MapRange, self).__init__(begin, end)
        self._units = None
        if isinstance(map_to_start, str):
            # ToUnicode destination: UTF-16BE code units, the last one
            # increases along the range
            self._units = _utf16_units(map_to_start)
            map_to_start = HexString(map_to_start).as_int
        self.map_to_start = map_to_start

    def __getitem__(self, item: str):
        """
        >>> r = MapRange("00", "04", 5)
        >>> r["00"], r["01"], r["04"]
        ('\\x05', '\\x06', '\\t')
        >>> r["05"]
        Traceback (most recent call last):
        ...
        KeyError: '05'
        >>> r["ZZ"]
        Traceback (most recent call last):
        ...
        KeyError: 'ZZ'
        >>> r = MapRange("00", "04", 0x10FFFF)
        >>> r["00"]
        '\U0010ffff'
        >>> r["01"], r["02"], r["03"], r["04"]
        ('�', '�', '�', '�')

        A hexadecimal destination is UTF-16BE: the last code unit increases.

        >>> r = MapRange("10", "12", "D83DDE00")
        >>> r["10"] == "\U0001F600", r["11"] == "\U0001F601", r["12"] == "\U0001F602"
        (True, True, True)
        >>> r = MapRange("0001", "0002", "00660069")
        >>> r["0001"], r["0002"]
        ('fi', 'fj')
        """
        if item not in self:
            raise KeyError(item)

        offset = HexString(item).as_int - self.int_begin
        if self._units is not None:
            if not self._units:
                return ""
            units = self._units[:-1] + [self._units[-1] + offset]
            if units[-1] > 0xFFFF:
                return _REPLACEMENT_CHARACTER
            return _utf16_to_str(units)

        code = self.map_to_start + offset
        if 0 <= code <= 0x10FFFF:
            # valid unicode range
            val = chr(code)
        else:
            val = chr(0xFFFD) # unicode REPLACEMENT CHARACTER

        return val

    def get(self, item, default=None):
        """
        >>> r = MapRange("00", "04", "05")
        >>> r.get("00"), r.get("01", None), r.get("04")
        ('\\x05', '\\x06', '\\t')
        >>> r.get("05") is None
        True
        >>> r.get("05", -1)
        -1
        """
        try:
            res = self[item]
        except KeyError:
            res = default
        return res

    def __repr__(self):
        return "<MapRange:{self.begin}-{self.end},{self.map_to_start}>".format(self=self)


class BFChar(object):
    """ Single char mapped to code hex value or named char.
        Doesn't need to use int convertions.
        Follows MapRange interface
    """

    def __init__(self, begin: str, mapped: str):
        self.begin = begin.upper()
        self.mapped = mapped.upper() if not mapped.startswith("/") else mapped

    def match_size(self, item: str):
        return len(item) == len(self.begin)

    def __contains__(self, item: str):
        """
        >>> HexString("0a") in BFChar("0A", "FF00")
        True
        >>> HexString("0a") in BFChar("0A", "/yen")
        True
        >>> HexString("000a") in BFChar("0A", "/yen")
        False
        >>> HexString("0B") in BFChar("0A", "FF00")
        False
        """
        return item.upper() == self.begin

    def __repr__(self):
        return "<BFChar:{self.begin}:{self.mapped}>".format(self=self)

    def __len__(self):
        """
        >>> len(BFChar("00", "FF00"))
        1
        """
        return 1

    def __getitem__(self, item: str):
        """

        Single characted encoded

        >>> r = BFChar("00", "67")
        >>> r["00"]
        'g'

        >>> r = BFChar("0000", "AF00")
        >>> r["0000"]
        '꼀'

        BFChar may encode several characters:

        >>> r = BFChar("0000", "AF000067")
        >>> r["0000"]
        '꼀g'

        >>> r = BFChar("1E", "00660069")
        >>> r["1E"]
        'fi'

        The destination is UTF-16BE: a surrogate pair is one character and a
        lone surrogate, which is not text, gives U+FFFD.

        >>> BFChar("01", "D83DDE00")["01"] == "\U0001F600"
        True
        >>> BFChar("01", "D83D")["01"] == "\ufffd"
        True

        It also may contain PostScript character names

        >>> r = BFChar("00", "/yen")
        >>> r["00"]
        '¥'

        >>> r = BFChar("35", "0035")
        >>> r["35"]
        '5'

        >>> r["05"]
        Traceback (most recent call last):
        ...
        KeyError: '05'
        >>> r["0000"]
        Traceback (most recent call last):
        ...
        KeyError: '0000'
        """
        if item != self.begin:
            raise KeyError(item)
        if self.mapped.startswith('/'):
            val = PS_CHARNAMES.get(self.mapped[1:], self.mapped)
        else:
            # decode
            val = _utf16_to_str(_utf16_units(self.mapped))
        return val

    def get(self, item, default=None):
        """
        >>> r = BFChar("00", "/UnKn0Wn")
        >>> r.get("00")
        '/UnKn0Wn'
        >>> r.get("05", "/")
        '/'
        >>> r.get("0000") is None
        True
        """
        try:
            res = self[item]
        except KeyError:
            res = default
        return res


class CodespaceRanges(object):

    def __init__(self):
        self.ranges = []

    def __bool__(self):
        return bool(self.ranges)

    def __contains__(self, item: str):
        """
        >>> cr = CodespaceRanges()
        >>> cr.add(Range("02", "1E"))
        >>> cr.add(Range("FA", "FF"))
        >>> "0A" in cr
        True
        >>> "02" in cr
        True
        >>> '1E' in cr
        True
        >>> 'fb' in cr
        True
        >>> "2f" in cr
        False
        >>> "f9" in cr
        False
        >>> cr = CodespaceRanges()
        >>> cr.add(Range("02", "02"))
        >>> "02" in cr
        True
        >>> "03" in cr
        False
        """
        return any(item in r for r in self.ranges)

    def add(self, robj):
        self.ranges.append(robj)

    @property
    def max(self):
        """
        >>> cr = CodespaceRanges()
        >>> cr.add(Range("02", "1e"))
        >>> cr.add(Range("FA", "FF"))
        >>> cr.max
        255
        """
        return max(r.int_end for r in self.ranges)

    @property
    def as_list(self):
        """List every code of the ranges, sorted and without duplicates.

        A list is only built for at most ``MAX_LISTED_CODES`` codes, because
        a range such as ``<00000000> <FFFFFFFF>`` has billions of them; use
        ``len()`` and ``in`` for large ranges.

        >>> cr = CodespaceRanges()
        >>> cr.add(Range('02', '05'))
        >>> cr.add(Range(HexString("FA"), HexString("FF")))
        >>> cr.as_list
        ['02', '03', '04', '05', 'FA', 'FB', 'FC', 'FD', 'FE', 'FF']
        >>> cr.add(Range('00000000', 'FFFFFFFF'))
        >>> cr.as_list
        Traceback (most recent call last):
        ...
        ValueError: 4294967306 codes are too many to list (maximum 1048576): use len() and "in"
        """
        count = len(self)
        if count > MAX_LISTED_CODES:
            raise ValueError(
                '{} codes are too many to list (maximum {}): '
                'use len() and "in"'.format(count, MAX_LISTED_CODES))
        res = []
        for size, intervals in sorted(self._merged_intervals().items()):
            for begin, end in intervals:
                res.extend(
                    HexString(hex(n)[2:].upper().zfill(size))
                    for n in range(begin, end + 1)
                )
        return sorted(res)

    def __len__(self):
        """Number of distinct codes, computed without listing them.

        >>> cr = CodespaceRanges()
        >>> cr.add(Range("02", "05"))
        >>> cr.add(Range(HexString("FA"), HexString("FF")))
        >>> len(cr)
        10

        Overlapping ranges count once; codes of different lengths are
        different codes.

        >>> cr.add(Range("04", "07"))
        >>> cr.add(Range("0004", "0007"))
        >>> len(cr)
        16
        >>> cr.add(Range("00000000", "FFFFFFFF"))
        >>> len(cr)
        4294967312
        """
        return sum(
            end - begin + 1
            for intervals in self._merged_intervals().values()
            for begin, end in intervals
        )

    def _merged_intervals(self):
        """ ``{code length: [(first, last), ...]}`` with overlapping and adjacent ranges joined """
        by_size = {}
        for r in self.ranges:
            by_size.setdefault(r.size, []).append((r.int_begin, r.int_end))
        merged = {}
        for size, intervals in by_size.items():
            intervals.sort()
            joined = [intervals[0]]
            for begin, last in intervals[1:]:
                start, end = joined[-1]
                if begin > end + 1:
                    joined.append((begin, last))
                elif last > end:
                    joined[-1] = (start, last)
            merged[size] = joined
        return merged

    def __repr__(self):
        rr = repr(self.ranges)
        if len(rr) > 50:
            rr = rr[:50] + " ..."
        return "<CodespaceRanges:ranges={}>".format(rr)

    def merge(self, other):
        """
        >>> cr1 = CodespaceRanges()
        >>> cr1.add(Range("02", "05"))
        >>> cr2 = CodespaceRanges()
        >>> cr2.add(Range("000A", "000B"))
        >>> cr1.merge(cr2)
        >>> cr1.as_list
        ['000A', '000B', '02', '03', '04', '05']
        """
        self.ranges.extend(other.ranges)


class MappedCodespaceRanges(CodespaceRanges):

    def __init__(self):
        super(MappedCodespaceRanges, self).__init__()
        self._indexed_length = -1
        self._exact = {}
        self._intervals = {}
        self._interval_starts = {}
        self._interval_max_ends = {}

    def _build_index(self):
        if self._indexed_length == len(self.ranges):
            return

        exact = {}
        intervals = {}
        for order, item in enumerate(self.ranges):
            if isinstance(item, BFChar):
                exact.setdefault(item.begin, (order, item))
            else:
                intervals.setdefault(item.size, []).append(
                    (item.int_begin, item.int_end, order, item)
                )

        interval_starts = {}
        interval_max_ends = {}
        for size, values in intervals.items():
            values.sort(key=lambda value: (value[0], value[2]))
            interval_starts[size] = [value[0] for value in values]
            max_ends = []
            max_end = -1
            for value in values:
                max_end = max(max_end, value[1])
                max_ends.append(max_end)
            interval_max_ends[size] = max_ends

        self._exact = exact
        self._intervals = intervals
        self._interval_starts = interval_starts
        self._interval_max_ends = interval_max_ends
        self._indexed_length = len(self.ranges)

    @property
    def code_lengths(self):
        self._build_index()
        lengths = set(len(code) for code in self._exact)
        lengths.update(self._intervals)
        return sorted(lengths)

    def _find_interval(self, item):
        values = self._intervals.get(len(item), ())
        if not values:
            return None

        try:
            value = HexString(item).as_int
        except ValueError:
            return None
        starts = self._interval_starts[len(item)]
        max_ends = self._interval_max_ends[len(item)]
        index = bisect_right(starts, value) - 1
        match = None
        while index >= 0:
            if max_ends[index] < value:
                break
            candidate = values[index]
            if value <= candidate[1] and (match is None or candidate[2] < match[0]):
                match = (candidate[2], candidate[3])
            index -= 1
        return match

    def __getitem__(self, item):
        """
        >>> r = MappedCodespaceRanges()
        >>> r.add(MapRange("00", "04", 5))
        >>> r.add(MapRange("06", "0A", 106))
        >>> r["00"], r["04"], r["06"], r["07"], r["08"]
        ('\\x05', '\\t', 'j', 'k', 'l')
        >>> r["05"]
        Traceback (most recent call last):
        ...
        KeyError: '05'
        >>> r["20"]
        Traceback (most recent call last):
        ...
        KeyError: '20'
        """
        self._build_index()
        original = item
        item = item.upper()
        exact = self._exact.get(item)
        interval = self._find_interval(item)
        if exact is not None and (interval is None or exact[0] < interval[0]):
            return exact[1][item]
        if interval is not None:
            return interval[1][item]
        raise KeyError(original)

    def merge(self, other):
        super(MappedCodespaceRanges, self).merge(other)
        self._indexed_length = -1

    def get(self, item, default=None):
        """
        >>> r = MappedCodespaceRanges()
        >>> r.add(MapRange("00", "04", 5))
        >>> r.add(MapRange('06', '0a', 106))
        >>> r.get('05') is None
        True
        >>> r.get('05', -1)
        -1
        >>> r.get('00'), r.get('04'), r.get('06', -1), r.get('07', None), r.get('08')
        ('\\x05', '\\t', 'j', 'k', 'l')
        """
        try:
            res = self[item]
        except KeyError:
            res = default
        return res

    @property
    def as_dict(self):
        """
        >>> r = MappedCodespaceRanges()
        >>> r.add(MapRange("00", "04", 5))
        >>> r.add(MapRange('06', '0a', 106))
        >>> r.as_dict == {'00': '\\x05', '01': '\\x06', '02': '\\x07', '03': '\\x08', '04': '\\t', '06': 'j', '07': 'k', '08': 'l', '09': 'm', '0A': 'n'}
        True
        """
        return {item: self[item] for item in self.as_list}

    def __repr__(self):
        rr = repr(self.ranges)
        if len(rr) > 50:
            rr = rr[:50] + " ..."
        return "<MappedCodespaceRanges:ranges={}>".format(rr)


class CMapResource(object):

    def __init__(self, name, codespace_ranges=None, cid_ranges=None, notdef_ranges=None, bf_ranges=None):
        self.name = name
        self.codespace_ranges=codespace_ranges
        self.cid_ranges = cid_ranges
        self.notdef_ranges = notdef_ranges
        self.bf_ranges = bf_ranges

    def __repr__(self):
        return "<CMapResource {self.name}:codespace_ranges={self.codespace_ranges!r}," \
               "cid_ranges={self.cid_ranges!r}," \
               "notdef_ranges={self.notdef_ranges!r}," \
               "bf_ranges={self.bf_ranges!r}>".format(self=self)




if __name__ == "__main__":
    import doctest
    doctest.testmod()
