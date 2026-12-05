import datetime
import re

from dateutil import tz

from .constants import ESCAPED_CHARS


RE_PDF_DATETIME = re.compile(
    r"^D:(\d{4})(\d\d)?(\d\d)?(\d\d)?(\d\d)?(\d\d)?"
    r"(?:(Z)(?:00'?(?:00'?)?)?|([+\-])(\d\d)'?(?:(\d\d)'?)?)?\Z",
    re.ASCII,
)


class cached_property(object):
    """ A property that is only computed once per instance and then replaces
        itself with an ordinary attribute. Deleting the attribute resets the
        property. """

    def __init__(self, func):
        self.__doc__ = func.__doc__
        self.func = func

    def __get__(self, obj, cls):
        if obj is None: return self
        value = obj.__dict__[self.func.__name__] = self.func(obj)
        return value


def pdf_escape_string(s: str):
    res = ""
    for c in s:
        res += ESCAPED_CHARS.get(c, c)
    return res


def from_pdf_datetime(s):
    """ Parses PDF datetime into pythonic datetime

    :param s: string in PDF datetime format D:YYYYMMDDHHmmSSOHH'mm'. Trailing
        parts may be left out (``D:2021``, ``D:20210212``) and the closing
        apostrophe of the offset is optional; a value without an offset gives
        a naive datetime. The offset sign must be ``+``, ``-`` or ``Z``
        (uppercase only).
    :return: datetime
    :raises ValueError: if the string is not a valid PDF date, including
        offsets of 24 hours or more

    >>> from_pdf_datetime("D:20210212014204Z00'00'")
    datetime.datetime(2021, 2, 12, 1, 42, 4, tzinfo=tzutc())

    >>> from_pdf_datetime("D:20210212014204+01'00'")
    datetime.datetime(2021, 2, 12, 1, 42, 4, tzinfo=tzoffset(None, 3600))

    >>> from_pdf_datetime("D:20210212014204-01'00'")
    datetime.datetime(2021, 2, 12, 1, 42, 4, tzinfo=tzoffset(None, -3600))

    >>> from_pdf_datetime("D:20210212014204+01'00")
    datetime.datetime(2021, 2, 12, 1, 42, 4, tzinfo=tzoffset(None, 3600))

    >>> from_pdf_datetime("D:20210212014204Z")
    datetime.datetime(2021, 2, 12, 1, 42, 4, tzinfo=tzutc())

    >>> from_pdf_datetime("D:20210212")
    datetime.datetime(2021, 2, 12, 0, 0)

    >>> from_pdf_datetime("D:2021")
    datetime.datetime(2021, 1, 1, 0, 0)

    >>> from_pdf_datetime("D:20210212014204?01'00'")
    Traceback (most recent call last):
    ...
    ValueError: Incorrect pdf time value D:20210212014204?01'00'. Expected D:YYYYMMDDHHmmSSOHH'mm'

    >>> from_pdf_datetime("D:20210212014204+25'00'")
    Traceback (most recent call last):
    ...
    ValueError: Incorrect pdf time value D:20210212014204+25'00'. Expected D:YYYYMMDDHHmmSSOHH'mm'

    >>> from_pdf_datetime("blablabla")
    Traceback (most recent call last):
    ...
    ValueError: Incorrect pdf time value blablabla. Expected D:YYYYMMDDHHmmSSOHH'mm'

    """
    error = ValueError(
        "Incorrect pdf time value {}. Expected D:YYYYMMDDHHmmSSOHH'mm'".format(s))
    match = RE_PDF_DATETIME.match(s) if isinstance(s, str) else None
    if not match:
        raise error
    year, month, day, hour, minute, second, zulu, sign, off_h, off_m = \
        match.groups()
    try:
        value = datetime.datetime(
            int(year), int(month or 1), int(day or 1),
            int(hour or 0), int(minute or 0), int(second or 0))
        if zulu:
            return value.replace(tzinfo=tz.tzutc())
        if not sign:
            return value
        seconds = int(off_h or 0) * 3600 + int(off_m or 0) * 60
        if int(off_h or 0) > 23 or int(off_m or 0) > 59:
            raise ValueError("offset out of range")
        if sign == "-":
            seconds = -seconds
        return value.replace(
            tzinfo=tz.tzoffset(None, seconds) if seconds else tz.tzutc())
    except ValueError:
        raise error from None


_LANGUAGE_ESCAPE = re.compile("\x1b[A-Za-z]{2,3}(?:-[A-Za-z]{2})?\x1b")


def decode_pdf_text_string(data):
    """ Decodes a PDF text string (ISO 32000-1, 7.9.2.2) into ``str``.

    UTF-16BE (and, tolerated, UTF-16LE) with a byte order mark and UTF-8 with
    a byte order mark are recognised. Anything else is UTF-8 when it is valid
    UTF-8 (this includes plain ASCII) and PDFDocEncoding otherwise. Language
    escape sequences are removed. Invalid input never raises: undecodable
    bytes and lone surrogates become U+FFFD.

    :param data: ``bytes``, or a hexadecimal string without brackets
    :return: str

    >>> decode_pdf_text_string(b"\\xfe\\xff\\x04\\x16\\x00!")
    'Ж!'
    >>> decode_pdf_text_string(b"caf\\xe9")
    'café'
    >>> decode_pdf_text_string(b"\\xfe\\xff\\xd8\\x00")
    '\\ufffd'
    """
    if isinstance(data, str):
        digits = "".join(data.split())
        if len(digits) % 2:
            digits += "0"
        try:
            data = bytes.fromhex(digits)
        except ValueError:
            return data
    if data.startswith(b"\xfe\xff"):
        text = data[2:].decode("utf-16-be", "replace")
    elif data.startswith(b"\xff\xfe"):
        text = data[2:].decode("utf-16-le", "replace")
    elif data.startswith(b"\xef\xbb\xbf"):
        text = data[3:].decode("utf-8", "replace")
    else:
        try:
            return data.decode("utf-8")
        except UnicodeDecodeError:
            from .codecs.pdfdoc import PdfDocCodec

            return PdfDocCodec.decode(data)[0]
    return _LANGUAGE_ESCAPE.sub("", text)
