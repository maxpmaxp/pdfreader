import logging
log = logging.getLogger(__name__)

from base64 import  a85decode

from ..constants import WHITESPACES

filter_names = ('ASCII85Decode', 'A85')


def _decode_prefix(data):
    """ Decodes the groups of five characters which are readable in front of the first damaged one """
    out = bytearray()
    index = 0
    while index < len(data):
        if data[index] == 0x7a:  # z: four zero bytes
            out.extend(b'\0\0\0\0')
            index += 1
            continue
        group = data[index:index + 5]
        if any(not 0x21 <= c <= 0x75 for c in group):
            break
        padded = len(group)
        if padded == 1:
            break
        value = 0
        for c in group + b'u' * (5 - padded):
            value = value * 85 + c - 0x21
        if value > 0xFFFFFFFF:
            break
        out.extend(value.to_bytes(4, 'big')[:padded - 1])
        index += 5
    return bytes(out)


def decode(data, *_):
    """
    >>> from base64 import a85encode
    >>> data = a85encode(b'sample data') + b'~>'
    >>> decode(data)
    b'sample data'

    >>> data = b"{BROKEN_STREAM"
    >>> decode(data)
    b''
    """
    # filter whitespaces
    data = data.translate(None, b''.join(WHITESPACES))
    end = data.find(b'~>')
    if end < 0:
        log.warning("ASCII85Decode: the EOD marker ~> is missing")
    else:
        if end + 2 < len(data):
            log.warning("ASCII85Decode: ignoring %d bytes after the EOD marker", len(data) - end - 2)
        data = data[:end]
    try:
        return a85decode(data)
    except (TypeError, ValueError) as error:
        res = _decode_prefix(data)
        log.warning("Damaged ASCII85Decode stream (%s), returning the %d bytes decoded before the error",
                    error, len(res))
    return res


if __name__ == "__main__":
    import doctest
    doctest.testmod()
