"""Write the seed corpora used by the fuzz targets (standard library only).

Usage: python fuzz/make_seeds.py OUT_DIR

Creates ``OUT_DIR/fuzz_document_seed_corpus.zip`` from the small sample PDFs
under ``doc/examples/pdfs`` plus the synthetic malformed files of
``pdfreader/_malformed.py``, ``OUT_DIR/fuzz_limits_seed_corpus.zip`` with the
same files behind a limits-profile selector byte (see ``fuzz_limits.py``), and
``OUT_DIR/fuzz_filters_seed_corpus.zip`` with one valid encoded stream per
filter, in the layout expected by ``fuzz_filters.py``.
"""

import base64
import importlib.util
import os
import struct
import sys
import zipfile
import zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SAMPLES = os.path.join(ROOT, "doc", "examples", "pdfs")
MAX_SEED_SIZE = 25000

PAYLOAD = b"BT /F1 12 Tf 72 720 Td (Hello, fuzzing world) Tj ET\n" * 4


def lzw_encode(data):
    """Minimal PDF LZW encoder (9-12 bit codes, early change 1)."""
    table = {bytes([i]): i for i in range(256)}
    bits = []
    width = 9

    def emit(code):
        bits.append((code, width))

    emit(256)
    current = b""
    for byte in data:
        candidate = current + bytes([byte])
        if candidate in table:
            current = candidate
            continue
        emit(table[current])
        if len(table) + 258 - 256 < 4093:
            table[candidate] = len(table) + 2
        else:
            emit(256)
            table = {bytes([i]): i for i in range(256)}
        width = min(12, max(9, (len(table) + 2 + 1).bit_length()))
        current = bytes([byte])
    if current:
        emit(table[current])
    emit(257)
    acc = nbits = 0
    out = bytearray()
    for code, w in bits:
        acc = (acc << w) | code
        nbits += w
        while nbits >= 8:
            nbits -= 8
            out.append((acc >> nbits) & 0xFF)
    if nbits:
        out.append((acc << (8 - nbits)) & 0xFF)
    return bytes(out)


def runlength_encode(data):
    out = bytearray()
    for i in range(0, len(data), 128):
        chunk = data[i:i + 128]
        out.append(len(chunk) - 1)
        out.extend(chunk)
    out.append(128)
    return bytes(out)


def synthetic_documents():
    """The generator's (name, bytes) cases, loaded by path so that pdfreader need not be installed."""
    path = os.path.join(ROOT, "pdfreader", "_malformed.py")
    spec = importlib.util.spec_from_file_location("pdfreader_malformed", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return [("synthetic-" + name, data) for name, data in module.cases()]


def limits_seeds(documents):
    """Every document behind each limits-profile selector byte of fuzz_limits.py."""
    for profile in range(6):
        for name, data in documents:
            yield "limits-%d-%s" % (profile, name), bytes([profile]) + data


def filter_seeds():
    """Seeds as (selector, 4 param bytes, data); see fuzz_filters.py."""
    encoded = [
        (0, base64.b16encode(PAYLOAD) + b">"),
        (1, base64.a85encode(PAYLOAD) + b"~>"),
        (2, lzw_encode(PAYLOAD)),
        (3, zlib.compress(PAYLOAD)),
        (4, runlength_encode(PAYLOAD)),
        (5, b"\x00\x10\x01\x80\x08\x40\x10\x01\x00\x10\x01"),
    ]
    for selector, data in encoded:
        yield "filter-%d" % selector, bytes([selector, 0, 0, 0, 0]) + data
    # A PNG-predictor Flate stream: one row of 8 columns, filter type "Up".
    rows = b"".join(b"\x02" + bytes(range(r, r + 8)) for r in range(0, 32, 8))
    yield "flate-predictor", struct.pack("BBBBB", 3, 12, 8, 0, 0) + zlib.compress(rows)


def write_zip(path, items):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in items:
            archive.writestr(name, data)


def main(out):
    if not os.path.isdir(out):
        os.makedirs(out)
    documents = []
    for name in sorted(os.listdir(SAMPLES)):
        path = os.path.join(SAMPLES, name)
        if name.endswith(".pdf") and os.path.getsize(path) <= MAX_SEED_SIZE:
            with open(path, "rb") as source:
                documents.append((name, source.read()))
    synthetic = synthetic_documents()
    write_zip(os.path.join(out, "fuzz_document_seed_corpus.zip"), documents + synthetic)
    write_zip(os.path.join(out, "fuzz_limits_seed_corpus.zip"), limits_seeds(synthetic))
    write_zip(os.path.join(out, "fuzz_filters_seed_corpus.zip"), filter_seeds())


if __name__ == "__main__":
    main(sys.argv[1])
