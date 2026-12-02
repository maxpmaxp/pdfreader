import logging
log = logging.getLogger(__name__)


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
    """
    if predictor is None:
        predictor = 1
    if columns is None:
        columns = 1

    if predictor == 1:
        res = data
    elif predictor == 2:
        raise ValueError("TIFF prediction not implemented")
    elif 10 <= predictor <= 15:
        if not data:
            return data
        if not all(
                isinstance(value, int) and value > 0
                for value in (columns, colors, bits_per_component)):
            raise ValueError("Invalid predictor row geometry")
        row_length = (columns * colors * bits_per_component + 7) // 8
        row_size = row_length + 1
        if row_length > len(data) - 1 or len(data) % row_size:
            raise ValueError("Invalid predictor row geometry")
        bytes_per_pixel = max(1, (colors * bits_per_component + 7) // 8)
        previous = bytearray(row_length)
        result = bytearray()
        for i in range(0, len(data), row_size):
            filter_type = data[i]
            row = bytearray(data[i + 1:i + row_size])
            if filter_type > 4:
                log.debug(
                    "Unexpected predictor {} in row {}. Expected value {}, columns {}"
                    .format(filter_type + 10, i, predictor, columns)
                )
            else:
                for column, value in enumerate(row):
                    left = row[column - bytes_per_pixel] \
                        if column >= bytes_per_pixel else 0
                    above = previous[column]
                    upper_left = previous[column - bytes_per_pixel] \
                        if column >= bytes_per_pixel else 0
                    if filter_type == 1:
                        value += left
                    elif filter_type == 2:
                        value += above
                    elif filter_type == 3:
                        value += (left + above) // 2
                    elif filter_type == 4:
                        value += _paeth(left, above, upper_left)
                    row[column] = value & 255
            result.extend(row)
            previous = row
        res = bytes(result)

    else:
        raise ValueError("Unknown predictor type {}".format(predictor))
    return res
