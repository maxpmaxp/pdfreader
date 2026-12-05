"""Resource limits of the stream filters."""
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


def exceeded(filter_name):
    """ The error to raise when a filter output goes beyond MAX_DECODED_SIZE """
    return FilterLimitError(
        "The {} output is larger than the limit of {} bytes.".format(filter_name, MAX_DECODED_SIZE),
        filter=filter_name,
        recovery_action="raise pdfreader.filters.limits.MAX_DECODED_SIZE or skip the stream",
    )
