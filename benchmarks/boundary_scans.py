#!/usr/bin/env python
"""Deterministic microbenchmarks for parser boundary scans."""

import argparse
import hashlib
import json
import os
import statistics
import sys
import time


PROJECT_ROOT = os.environ.get(
    'PDFREADER_BENCHMARK_PROJECT_ROOT',
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
)
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)


def _facts(data):
    return {
        "length": len(data),
        "sha256": hashlib.sha256(data).hexdigest(),
    }


def _malformed_stream(size):
    from pdfreader.buffer import Buffer
    from pdfreader.parsers.base import BasicTypesParser

    payload = b'x' * size
    parser = BasicTypesParser(
        Buffer(b'stream\n' + payload + b'\nendstream', 0, 1024)
    )
    data = parser._stream({'Length': 1}).stream
    return _facts(data), getattr(parser, 'boundary_scan_stats', {})


def _inline_image(size):
    from pdfreader.buffer import Buffer
    from pdfreader.parsers.inlineimage import InlineImageParser

    payload = b'x' * size
    parser = InlineImageParser(
        Buffer(b'BI /W 1 /H 1 ID ' + payload + b' EI Q', 0, 1024)
    )
    data = parser.inline_image().data
    return _facts(data), getattr(parser, 'boundary_scan_stats', {})


def _endobj(size):
    from pdfreader.buffer import Buffer
    from pdfreader.parsers.document import RegistryPDFParser

    parser = RegistryPDFParser.__new__(RegistryPDFParser)
    parser.buffer = Buffer(b'x' * size + b'endobj\n1 0 obj', 0, 1024)
    parser.skip_until_next_indirect_object()
    data = str(parser.buffer.position).encode('ascii')
    return _facts(data), getattr(parser, 'boundary_scan_stats', {})


CASES = {
    'endobj': _endobj,
    'inline_image': _inline_image,
    'malformed_stream': _malformed_stream,
}


def run(case_names, size, repeat):
    results = {}
    for name in case_names:
        elapsed = []
        facts = None
        scan_statistics = None
        for _ in range(repeat):
            started = time.perf_counter()
            current_facts, current_statistics = CASES[name](size)
            elapsed.append(time.perf_counter() - started)
            if facts is not None and current_facts != facts:
                raise RuntimeError('{} semantics changed'.format(name))
            facts = current_facts
            scan_statistics = current_statistics
        results[name] = {
            'facts': facts,
            'median_seconds': statistics.median(elapsed),
            'scan_statistics': scan_statistics,
        }
    return {
        'cases': results,
        'repeat': repeat,
        'size': size,
    }


def _parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        '--case',
        action='append',
        choices=sorted(CASES),
        dest='cases',
        help='Case to run; repeat the option for multiple cases.',
    )
    parser.add_argument('--output', help='Write JSON to this path.')
    parser.add_argument('--repeat', type=int, default=5)
    parser.add_argument('--size', type=int, default=256 * 1024)
    args = parser.parse_args(argv)
    if args.repeat < 1:
        parser.error('--repeat must be positive')
    if args.size < 1:
        parser.error('--size must be positive')
    return args


def main(argv=None):
    args = _parse_args(argv)
    result = run(args.cases or sorted(CASES), args.size, args.repeat)
    payload = json.dumps(result, indent=2, sort_keys=True) + '\n'
    if args.output:
        with open(args.output, 'w') as output:
            output.write(payload)
    else:
        sys.stdout.write(payload)


if __name__ == '__main__':
    main()
