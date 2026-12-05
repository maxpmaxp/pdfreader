import logging
import sys
from array import array
from itertools import accumulate
log = logging.getLogger(__name__)

from ..exceptions import FilterLimitError, UnsupportedFilterError

TIFF_BITS_PER_COMPONENT = (1, 2, 4, 8, 16)
#: Largest number of samples in one row of 1, 2 or 4 bit data: such a row is unpacked
#: to one Python object per sample, so its size is bounded independently of the data size.
MAX_SUBBYTE_SAMPLES_IN_ROW = 1 << 22


def _paeth(left, above, upper_left):
    estimate = left + above - upper_left
    left_distance = abs(estimate - left)
    above_distance = abs(estimate - above)
    upper_left_distance = abs(estimate - upper_left)
    if left_distance <= above_distance and left_distance <= upper_left_distance:
        return left
    if above_distance <= upper_left_distance:
        return above
    return upper_left


def _add_modulo_256(first, second):
    """ Sum of two equally long byte strings, every byte modulo 256 (no carry between bytes) """
    size = len(first)
    low = int.from_bytes(b"\x7f" * size, "big")
    high = low ^ int.from_bytes(b"\xff" * size, "big")
    first, second = int.from_bytes(first, "big"), int.from_bytes(second, "big")
    return (((first & low) + (second & low)) ^ ((first ^ second) & high)).to_bytes(size, "big")


def _running_sum_modulo_256(values):
    """ Every byte plus all the bytes before it, modulo 256 """
    sums = array("Q", accumulate(values)).tobytes()
    # the lowest byte of every 8 byte sum
    return sums[::8] if sys.byteorder == "little" else sums[7::8]


def _whole_rows(data, row_size, predictor):
    """ Drops the incomplete last row of damaged data, the complete rows are still readable """
    extra = len(data) % row_size
    if extra:
        log.warning("Predictor %s: dropping the incomplete last row (%d of %d bytes)",
                    predictor, extra, row_size)
        data = data[:len(data) - extra]
    return data


def _remove_tiff_predictor(data, row_length, columns, colors, bits_per_component):
    """ TIFF predictor 2: every sample is stored as the difference to the same component of the
        previous pixel of its row (modulo 2 ** bits_per_component). """
    if bits_per_component not in TIFF_BITS_PER_COMPONENT:
        raise UnsupportedFilterError(
            "TIFF predictor with {} bits per component is not supported.".format(bits_per_component),
            recovery_action="use another decoder or obtain a PDF with a supported predictor",
        )
    result = bytearray(data)
    if bits_per_component == 8:
        for start in range(0, len(result), row_length):
            for color in range(min(colors, row_length)):
                end = start + row_length
                result[start + color:end:colors] = _running_sum_modulo_256(result[start + color:end:colors])
    elif bits_per_component == 16:
        step = 2 * colors
        for start in range(0, len(result), row_length):
            for i in range(start + step, start + row_length, 2):
                value = (((result[i - step] << 8) | result[i - step + 1]) +
                         ((result[i] << 8) | result[i + 1])) & 0xFFFF
                result[i] = value >> 8
                result[i + 1] = value & 255
    else:
        bits = bits_per_component
        mask = (1 << bits) - 1
        per_byte = 8 // bits
        samples_in_row = columns * colors
        if samples_in_row > MAX_SUBBYTE_SAMPLES_IN_ROW and len(result):
            raise FilterLimitError(
                "A TIFF predictor row of {} samples of {} bits is too long to be unpacked.".format(
                    samples_in_row, bits),
                filter="TIFF predictor",
                recovery_action="skip the stream",
            )
        for start in range(0, len(result), row_length):
            samples = [(result[start + n // per_byte] >> (8 - bits * (n % per_byte + 1))) & mask
                       for n in range(samples_in_row)]
            for n in range(colors, samples_in_row):
                samples[n] = (samples[n] + samples[n - colors]) & mask
            row = bytearray(row_length)
            for n, value in enumerate(samples):
                row[n // per_byte] |= value << (8 - bits * (n % per_byte + 1))
            result[start:start + row_length] = row
    return bytes(result)


def _remove_predictors(data, predictor=None, columns=None, colors=1,
                       bits_per_component=8):
    """ Remove LZW/Flate predictors
    1 - No prediction
    2 - TIFF predictor 2
    10 - PNG None
    11 - PNG Sub
    12 - PNG Up
    13 - PNG Average
    14 - PNG Paeth
    15 - PNG Optimum

    The incomplete last row of damaged data is dropped (with a warning).
    """
    if predictor is None:
        predictor = 1
    if columns is None:
        columns = 1

    if predictor == 1:
        res = data
    elif predictor == 2 or 10 <= predictor <= 15:
        if not data:
            return data
        if not all(
                isinstance(value, int) and value > 0
                for value in (columns, colors, bits_per_component)):
            raise ValueError("Invalid predictor row geometry")
        row_length = (columns * colors * bits_per_component + 7) // 8
        if predictor == 2:
            res = _remove_tiff_predictor(
                _whole_rows(data, row_length, predictor), row_length, columns, colors, bits_per_component)
        else:
            res = _remove_png_predictor(
                _whole_rows(data, row_length + 1, predictor), predictor, columns, colors, bits_per_component,
                row_length)
    else:
        raise ValueError("Unknown predictor type {}".format(predictor))
    return res


def _remove_png_predictor(data, predictor, columns, colors, bits_per_component, row_length):
    if not data:
        return b''
    row_size = row_length + 1
    bytes_per_pixel = max(1, (colors * bits_per_component + 7) // 8)
    previous = bytes(row_length)
    result = bytearray()
    for i in range(0, len(data), row_size):
        filter_type = data[i]
        row = data[i + 1:i + row_size]
        if filter_type > 4:
            log.debug(
                "Unexpected predictor {} in row {}. Expected value {}, columns {}"
                .format(filter_type + 10, i, predictor, columns)
            )
        elif filter_type == 1:
            row = bytearray(row)
            for first in range(min(bytes_per_pixel, len(row))):
                row[first::bytes_per_pixel] = _running_sum_modulo_256(row[first::bytes_per_pixel])
        elif filter_type == 2:
            row = _add_modulo_256(row, previous[:len(row)])
        elif filter_type in (3, 4):
            row = _remove_average_or_paeth(bytearray(row), previous, bytes_per_pixel, filter_type == 4)
        result.extend(row)
        previous = row
    return bytes(result)


def _remove_average_or_paeth(row, previous, bytes_per_pixel, paeth):
    """ PNG filters Average and Paeth, which depend on the already restored left neighbour """
    for column in range(min(bytes_per_pixel, len(row))):
        above = previous[column]
        row[column] = (row[column] + (_paeth(0, above, 0) if paeth else above // 2)) & 255
    for column in range(bytes_per_pixel, len(row)):
        left = row[column - bytes_per_pixel]
        above = previous[column]
        if paeth:
            upper_left = previous[column - bytes_per_pixel]
            estimate = left + above - upper_left
            left_distance = abs(estimate - left)
            above_distance = abs(estimate - above)
            upper_left_distance = abs(estimate - upper_left)
            if left_distance <= above_distance and left_distance <= upper_left_distance:
                predicted = left
            elif above_distance <= upper_left_distance:
                predicted = above
            else:
                predicted = upper_left
        else:
            predicted = (left + above) // 2
        row[column] = (row[column] + predicted) & 255
    return row
