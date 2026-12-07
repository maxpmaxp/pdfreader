"""Resource limits of the stream filters."""
import contextlib
import threading

from ..exceptions import FilterLimitError

#: Largest number of bytes one ``FlateDecode``, ``LZWDecode`` or ``RunLengthDecode`` filter
#: may produce (512 MiB by default). A stream that decodes to more raises
#: :class:`~pdfreader.exceptions.FilterLimitError` instead of exhausting memory: a few
#: hundred kilobytes of Flate data can expand to hundreds of megabytes. Assign a different
#: number of bytes to change the limit, or ``None`` to remove it::
#:
#:     import pdfreader.filters.limits
#:     pdfreader.filters.limits.MAX_DECODED_SIZE = 2 * 1024 ** 3
MAX_DECODED_SIZE = 512 * 1024 * 1024


_local = threading.local()


def maximum():
    """ The decoded size limit in force for the current thread: ``MAX_DECODED_SIZE``, or the
        stricter cap of an enclosing :func:`decoded_size_cap`. ``None`` means no limit. """
    limit = MAX_DECODED_SIZE
    cap = getattr(_local, "cap", None)
    if cap is not None and (limit is None or cap < limit):
        return cap
    return limit


@contextlib.contextmanager
def decoded_size_cap(cap):
    """ Lowers the decoded size limit of the current thread (never raises it) while the block
        runs; ``None`` leaves it alone. Other threads are not affected. """
    previous = getattr(_local, "cap", None)
    if cap is not None and previous is not None and previous < cap:
        cap = previous
    _local.cap = cap if cap is not None else previous
    try:
        yield
    finally:
        _local.cap = previous


def exceeded(filter_name):
    """ The error to raise when a filter output goes beyond the decoded size limit """
    return FilterLimitError(
        "The {} output is larger than the limit of {} bytes.".format(filter_name, maximum()),
        filter=filter_name,
        recovery_action="raise pdfreader.filters.limits.MAX_DECODED_SIZE or skip the stream",
    )
