import zlib
import logging
log = logging.getLogger(__name__)

from ..exceptions import FilterException
from . import limits
from .predictors import _remove_predictors

filter_names = ('FlateDecode', 'Fl')


def _inflate(data):
    """ zlib.decompress() which stops at limits.MAX_DECODED_SIZE """
    limit = limits.MAX_DECODED_SIZE
    inflater = zlib.decompressobj()
    if limit is None:
        res = inflater.decompress(data)
    else:
        res = inflater.decompress(data, limit + 1)
        if len(res) > limit:
            raise limits.exceeded('FlateDecode')
    if not inflater.eof:
        raise zlib.error("Incomplete or truncated stream")
    return res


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
