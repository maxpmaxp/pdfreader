from itertools import product, chain

from ..exceptions import FilterException, InvalidFilterError, UnsupportedFilterError
from . import ascii85, asciihex, flate, lzw, runlength, ccittfax,  dct, jbig2, jpx, crypt

decoders = (ascii85, asciihex, flate, lzw, runlength, ccittfax, dct, jbig2, jpx, crypt)

decoders_by_name = dict(chain.from_iterable(list(product(m.filter_names, [m])) for m in decoders))


def apply_filter(name, binary, params=None):
    if not isinstance(name, str):
        try:
            decoders_by_name.get(name)
        except TypeError as error:
            raise InvalidFilterError(
                "PDF stream filter name has an unsupported type.",
                filter=type(name).__name__,
                recovery_action="repair the stream filter definition",
            ) from error
        raise InvalidFilterError(
            "PDF stream filter name has an unsupported type.",
            filter=type(name).__name__,
            recovery_action="repair the stream filter definition",
        )

    filter_label = name if len(name) <= 64 else name[:61] + "..."
    try:
        decoder = decoders_by_name.get(name)
    except TypeError as error:
        raise InvalidFilterError(
            "PDF stream filter name has an unsupported type.",
            filter=type(name).__name__,
            recovery_action="repair the stream filter definition",
        ) from error
    if decoder is None:
        raise UnsupportedFilterError(
            "PDF stream filter {!r} is not supported."
            " Use another decoder or obtain a PDF with a supported filter.".format(filter_label),
            filter=filter_label,
            recovery_action="use another decoder or a supported stream filter",
        )
    try:
        return decoder.decode(binary, params or {})
    except FilterException:
        raise
    except NotImplementedError as error:
        raise UnsupportedFilterError(
            "PDF stream filter {!r} is not supported."
            " Use another decoder or obtain a PDF with a supported filter.".format(filter_label),
            filter=filter_label,
            recovery_action="use another decoder or a supported stream filter",
        ) from error
    except Exception as error:
        raise FilterException(
            "Unable to decode the PDF stream with its filter.",
            filter=filter_label,
            recovery_action="repair the stream or use another decoder",
        ) from error

# Not implemented:
# - dct
# - jbig2
# - jpx
# - crypt
