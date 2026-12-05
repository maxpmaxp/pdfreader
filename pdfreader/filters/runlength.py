import logging
log = logging.getLogger(__name__)

from . import limits


filter_names = ('RunLengthDecode', 'RL')


def decode(data, *_):
    """
    >>> data = bytes([5, 65, 66, 67, 68, 69, 70, 250, 55, 2, 65, 66, 67, 252, 53, 128])
    >>> decode(data)
    b'ABCDEF7777777ABC55555'

    >>> data = bytes([5, 65])
    >>> decode(data)
    b''

    >>> data = bytes([128])
    >>> decode(data)
    b''
    """
    res = bytearray()
    limit = limits.MAX_DECODED_SIZE
    index = 0
    size = len(data)
    while index < size:
        length = data[index]
        if length == 128:
            # the end of data marker
            return bytes(res)
        if length >= 129:
            count = 257 - length
            chunk = data[index + 1:index + 2] * count
            index += 2
        else:
            chunk = data[index + 1:index + length + 2]
            if len(chunk) != length + 1:
                break
            index += length + 2
        if not chunk:
            break
        if limit is not None and len(res) + len(chunk) > limit:
            raise limits.exceeded('RunLengthDecode')
        res += chunk

    log.error("Skipping broken stream")
    return b''


if __name__ == "__main__":
    import doctest
    doctest.testmod()
