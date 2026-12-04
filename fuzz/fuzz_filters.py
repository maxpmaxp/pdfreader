"""Atheris fuzz target: the stream filters via ``pdfreader.filters``.

Input layout: one selector byte (the filter), four parameter bytes and the
encoded stream. ``apply_filter`` is expected to raise only ``PDFException``
subclasses; hangs and runaway memory are reported by the fuzzer limits.
"""

import logging
import sys

import atheris

with atheris.instrument_imports(include=["pdfreader"]):
    from pdfreader import PDFException
    from pdfreader.filters import apply_filter

FILTERS = (
    "ASCIIHexDecode",
    "ASCII85Decode",
    "LZWDecode",
    "FlateDecode",
    "RunLengthDecode",
    "CCITTFaxDecode",
)
PREDICTORS = (1, 2, 10, 11, 12, 13, 14, 15)
BITS = (1, 2, 4, 8, 16)
# Reach and exceed the CCITT decoder's MAX_COLUMNS (1 << 17) cap.
COLUMNS = (1, 2, 7, 8, 64, 1728, 2048, 4096, 1 << 16, 1 << 17, 1 << 20)

logging.disable(logging.CRITICAL)


def build_params(name, raw):
    if name == "CCITTFaxDecode":
        return {
            "K": (-1, 0, 1, 2)[raw[0] & 3],
            "Columns": COLUMNS[raw[1] % len(COLUMNS)],
            "Rows": (0, 1, 8, 1 << 10, 1 << 21)[raw[2] % 5],
            "BlackIs1": bool(raw[3] & 1),
            "EncodedByteAlign": bool(raw[3] & 2),
            "EndOfLine": bool(raw[3] & 4),
            "EndOfBlock": bool(raw[3] & 8),
            "DamagedRowsBeforeError": raw[3] >> 4,
        }
    if name in ("FlateDecode", "LZWDecode"):
        params = {
            "Predictor": PREDICTORS[raw[0] % len(PREDICTORS)],
            "Colors": 1 + raw[1] % 4,
            "BitsPerComponent": BITS[raw[2] % len(BITS)],
            "Columns": COLUMNS[raw[3] % len(COLUMNS)],
        }
        if name == "LZWDecode":
            params["EarlyChange"] = raw[1] >> 7
        return params
    return {}


def TestOneInput(data):
    if len(data) < 5:
        return
    name = FILTERS[data[0] % len(FILTERS)]
    params = build_params(name, data[1:5])
    try:
        apply_filter(name, data[5:], params)
    except PDFException:
        pass


def main():
    atheris.Setup(sys.argv, TestOneInput)
    atheris.Fuzz()


if __name__ == "__main__":
    main()
