import zlib
import logging
log = logging.getLogger(__name__)

from ..exceptions import FilterException
from . import limits
from .predictors import _remove_predictors

filter_names = ('FlateDecode', 'Fl')


#: Number of input bytes handed to zlib at once. A damaged chunk is decoded again byte by byte
#: to keep everything that is readable in front of the damage.
_CHUNK_SIZE = 16 * 1024


def _feed(inflater, chunk, out, total):
    """ Decompresses chunk into the list out, never producing more than limits.MAX_DECODED_SIZE in total.
        :return: new total size of the output """
    limit = limits.MAX_DECODED_SIZE
    while chunk:
        if limit is None:
            produced = inflater.decompress(chunk)
        else:
            produced = inflater.decompress(chunk, limit + 1 - total)
        out.append(produced)
        total += len(produced)
        if limit is not None and total > limit:
            raise limits.exceeded('FlateDecode')
        chunk = inflater.unconsumed_tail
        if not produced:
            break
    return total


def _inflate(data):
    """ zlib.decompress() which stops at limits.MAX_DECODED_SIZE and returns the readable
        prefix of a truncated or damaged stream (a missing or wrong adler checksum included) """
    inflater = zlib.decompressobj()
    out = []
    total = 0
    position = 0
    problem = None
    while position < len(data) and not inflater.eof:
        chunk = data[position:position + _CHUNK_SIZE]
        try:
            total = _feed(inflater, chunk, out, total)
        except zlib.error as error:
            problem = error
            # the chunk output is lost: replay the stream up to the chunk, then byte by byte
            inflater = zlib.decompressobj()
            _feed(inflater, data[:position], [], 0)
            for index in range(len(chunk)):
                try:
                    total = _feed(inflater, chunk[index:index + 1], out, total)
                except zlib.error:
                    break
            break
        position += len(chunk)
    if problem is not None:
        log.warning("Damaged FlateDecode stream (%s), returning the %d bytes decoded before the error",
                    problem, total)
    elif not inflater.eof:
        log.warning("Incomplete FlateDecode stream, returning the %d bytes decoded", total)
    return b''.join(out)


def decode(data, params):
    """
    >>> from zlib import compress
    >>> data = compress(b'sample data')
    >>> decode(data, dict(Predictor=1))
    b'sample data'

    >>> data = b"BROKEN_STREAM"
    >>> decode(data, dict(Predictor=1))
    b''
    """
    try:
        data = _inflate(data)
        data = _remove_predictors(
            data,
            params.get("Predictor"),
            params.get("Columns"),
            params.get("Colors", 1),
            params.get("BitsPerComponent", 8),
        )
    except FilterException:
        raise
    except (ValueError, zlib.error):
        log.exception("Skipping broken stream")
        data = b''
    return data


if __name__ == "__main__":
    import doctest
    doctest.testmod()
