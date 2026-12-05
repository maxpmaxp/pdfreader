import logging
log = logging.getLogger(__name__)

from ..constants import WHITESPACES, DEFAULT_ENCODING


filter_names = ('ASCIIHexDecode', 'AHx')


def decode(data, *_):
    """
    >>> data = b"646174612073616d706c65>"
    >>> decode(data)
    b'data sample'

    >>> data = b"64617461207 3616d\\n706c65>"
    >>> decode(data)
    b'data sample'

    >>> data = b"64617461207 3616d\\n706c652>"
    >>> decode(data)
    b'data sample '

    >>> data = b"BROKEN_STREAM>"
    >>> decode(data)
    b''
    """
    end = data.find(b">")
    if end >= 0:
        data = data[:end]
    digits = bytes(data).translate(None, b"".join(WHITESPACES))
    if len(digits) % 2:
        digits += b"0"
    try:
        return bytes.fromhex(digits.decode(DEFAULT_ENCODING))
    except ValueError:
        # invalid characters on stream: keep what precedes the first broken pair
        log.exception("Skipping broken stream")
    res = bytearray()
    for i in range(0, len(digits), 2):
        try:
            res += bytes.fromhex(digits[i:i + 2].decode(DEFAULT_ENCODING))
        except ValueError:
            break
    return bytes(res)


if __name__ == "__main__":
    import doctest
    doctest.testmod()
