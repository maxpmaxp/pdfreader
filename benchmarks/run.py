#!/usr/bin/env python
import argparse
import gc
import hashlib
import json
import os
import platform
import statistics
import subprocess
import sys
import time
import tracemalloc
from collections import namedtuple
from decimal import Decimal


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURE_ROOT = os.path.join(PROJECT_ROOT, "doc", "examples", "pdfs")
EXPECTED_PATH = os.path.join(PROJECT_ROOT, "benchmarks", "expected.json")
SCHEMA_VERSION = 1

if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

Case = namedtuple("Case", "name fixture operation")
CASES = (
    Case("parse_tutorial", "tutorial-example.pdf", "parse"),
    Case("render_tutorial", "tutorial-example.pdf", "render"),
    Case("parse_form", "example-form.pdf", "parse"),
    Case("render_form", "example-form.pdf", "render"),
)
CASES_BY_NAME = dict((case.name, case) for case in CASES)


def _sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as source:
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _canonical(value):
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, bytes):
        return {"length": len(value), "sha256": _sha256_bytes(value)}
    if isinstance(value, dict):
        return dict(
            (str(key), _canonical(item))
            for key, item in sorted(value.items(), key=lambda pair: str(pair[0]))
        )
    if isinstance(value, (list, tuple)):
        return [_canonical(item) for item in value]
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    return str(value)


def _semantic_digest(summary):
    payload = json.dumps(
        summary,
        ensure_ascii=True,
        separators=(",", ":"),
        sort_keys=True,
    ).encode("utf-8")
    return _sha256_bytes(payload)


def _stream_lengths(contents):
    streams = contents if isinstance(contents, list) else [contents]
    return [len(stream.stream) for stream in streams]


def _parse_document(path):
    from pdfreader import PDFDocument

    source = open(path, "rb")
    try:
        document = PDFDocument(source)
        pages = list(document.pages())
        summary = {
            "header_version": document.header.version,
            "media_boxes": [_canonical(page.MediaBox) for page in pages],
            "page_count": len(pages),
            "stream_lengths": [_stream_lengths(page.Contents) for page in pages],
        }
        return source, summary
    except Exception:
        source.close()
        raise


def _image_summary(name, image, encoded_data):
    return {
        "bits_per_component": _canonical(image.BitsPerComponent),
        "encoded_sha256": _sha256_bytes(encoded_data),
        "filter": _canonical(image.Filter),
        "height": _canonical(image.Height),
        "name": str(name),
        "width": _canonical(image.Width),
    }


def _canvas_summary(canvas):
    images = [
        _image_summary(name, image, image.stream)
        for name, image in sorted(
            canvas.images.items(), key=lambda pair: str(pair[0])
        )
    ]
    inline_images = [
        _image_summary(index, image, image.data)
        for index, image in enumerate(canvas.inline_images)
    ]
    forms = [
        {"name": str(name), "canvas": _canvas_summary(form_canvas)}
        for name, form_canvas in sorted(
            canvas.forms.items(), key=lambda pair: str(pair[0])
        )
    ]
    return {
        "forms": forms,
        "images": images,
        "inline_images": inline_images,
        "strings": list(canvas.strings),
        "text_content_length": len(canvas.text_content),
        "text_content_sha256": _sha256_bytes(
            canvas.text_content.encode("utf-8")
        ),
    }


def _render_document(path):
    from pdfreader import SimplePDFViewer

    source = open(path, "rb")
    try:
        viewer = SimplePDFViewer(source)
        canvases = list(viewer)
        return source, canvases
    except Exception:
        source.close()
        raise


def _render_summary(canvases):
    return {
        "canvases": [_canvas_summary(canvas) for canvas in canvases],
        "page_count": len(canvases),
    }


def _canvas_facts(canvas):
    facts = {
        "forms": len(canvas.forms),
        "images": len(canvas.images),
        "inline_images": len(canvas.inline_images),
        "strings": len(canvas.strings),
    }
    for form_canvas in canvas.forms.values():
        nested = _canvas_facts(form_canvas)
        for key in facts:
            facts[key] += nested[key]
    return facts


def _facts(case, result, summary):
    if case.operation == "parse":
        return {
            "header_version": summary["header_version"],
            "page_count": summary["page_count"],
        }

    totals = {
        "forms": 0,
        "images": 0,
        "inline_images": 0,
        "page_count": len(result),
        "strings": 0,
    }
    for canvas in result:
        canvas_totals = _canvas_facts(canvas)
        for key in canvas_totals:
            totals[key] += canvas_totals[key]
    if case.name == "render_form":
        totals["first_page_fm9_text"] = "".join(
            result[0].forms["Fm9"].strings
        )
    return totals


def _max_rss_bytes():
    try:
        import resource
    except ImportError:
        return None

    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if sys.platform == "darwin":
        return int(value)
    return int(value * 1024)


def _worker(case, mode):
    path = os.path.join(FIXTURE_ROOT, case.fixture)
    gc.collect()
    if mode == "memory":
        tracemalloc.start()

    started = time.perf_counter()
    if case.operation == "parse":
        source, result = _parse_document(path)
    else:
        source, result = _render_document(path)
    elapsed = time.perf_counter() - started

    if mode == "memory":
        python_peak_bytes = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        max_rss_bytes = _max_rss_bytes()
    else:
        python_peak_bytes = None
        max_rss_bytes = None

    try:
        if case.operation == "parse":
            summary = result
        else:
            summary = _render_summary(result)
        facts = _facts(case, result, summary)
    finally:
        source.close()

    return {
        "facts": facts,
        "max_rss_bytes": max_rss_bytes,
        "python_peak_bytes": python_peak_bytes,
        "seconds": elapsed,
        "semantic_sha256": _semantic_digest(summary),
    }


def _invoke_worker(case, mode):
    environment = os.environ.copy()
    environment["PYTHONHASHSEED"] = "0"
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    process = subprocess.Popen(
        [
            sys.executable,
            os.path.abspath(__file__),
            "--_worker",
            case.name,
            "--_mode",
            mode,
        ],
        env=environment,
        stderr=subprocess.PIPE,
        stdout=subprocess.PIPE,
        universal_newlines=True,
    )
    stdout, stderr = process.communicate()
    if process.returncode:
        raise RuntimeError(
            "Benchmark worker failed for {} ({}):\n{}".format(
                case.name, mode, stderr
            )
        )
    try:
        return json.loads(stdout)
    except ValueError:
        raise RuntimeError(
            "Benchmark worker returned invalid JSON for {} ({}):\n{}\n{}".format(
                case.name, mode, stdout, stderr
            )
        )


def _load_expected():
    with open(EXPECTED_PATH) as source:
        return json.load(source)


def _verify_fixture(case, expected):
    path = os.path.join(FIXTURE_ROOT, case.fixture)
    actual = _sha256_file(path)
    wanted = expected["fixtures"][case.fixture]
    if actual != wanted:
        raise RuntimeError(
            "Fixture digest changed for {}: expected {}, got {}".format(
                case.fixture, wanted, actual
            )
        )


def _verify_semantics(case, result, expected):
    wanted = expected["cases"][case.name]
    if result["semantic_sha256"] != wanted["semantic_sha256"]:
        raise RuntimeError(
            "Semantic output changed for {}: expected {}, got {}".format(
                case.name,
                wanted["semantic_sha256"],
                result["semantic_sha256"],
            )
        )
    if result["facts"] != wanted["facts"]:
        raise RuntimeError(
            "Semantic facts changed for {}: expected {}, got {}".format(
                case.name, wanted["facts"], result["facts"]
            )
        )


def _environment(selected_cases):
    fixtures = sorted(set(case.fixture for case in selected_cases))
    return {
        "executable": sys.executable,
        "fixture_sha256": dict(
            (name, _sha256_file(os.path.join(FIXTURE_ROOT, name)))
            for name in fixtures
        ),
        "implementation": platform.python_implementation(),
        "platform": platform.platform(),
        "python_version": platform.python_version(),
    }


def _run(selected_cases, repeat, check_only):
    expected = _load_expected()
    if expected["schema_version"] != SCHEMA_VERSION:
        raise RuntimeError("Unsupported expected-results schema")

    results = {}
    for case in selected_cases:
        _verify_fixture(case, expected)
        runtime_results = []
        for unused_index in range(1 if check_only else repeat):
            result = _invoke_worker(case, "runtime")
            _verify_semantics(case, result, expected)
            runtime_results.append(result)

        entry = {
            "facts": runtime_results[0]["facts"],
            "median_seconds": statistics.median(
                item["seconds"] for item in runtime_results
            ),
            "seconds": [item["seconds"] for item in runtime_results],
            "semantic_sha256": runtime_results[0]["semantic_sha256"],
        }
        if not check_only:
            memory_result = _invoke_worker(case, "memory")
            _verify_semantics(case, memory_result, expected)
            entry["max_rss_bytes"] = memory_result["max_rss_bytes"]
            entry["python_peak_bytes"] = memory_result["python_peak_bytes"]
        results[case.name] = entry

    return {
        "cases": results,
        "environment": _environment(selected_cases),
        "schema_version": SCHEMA_VERSION,
    }


def _write_output(result, output):
    serialized = json.dumps(result, indent=2, sort_keys=True) + "\n"
    if output == "-":
        sys.stdout.write(serialized)
        return
    with open(output, "w") as destination:
        destination.write(serialized)


def _parse_args(argv):
    parser = argparse.ArgumentParser(
        description="Benchmark pdfreader's bundled tutorial and form fixtures."
    )
    parser.add_argument(
        "--case",
        action="append",
        choices=[case.name for case in CASES],
        dest="cases",
        help="Run only this case. May be repeated.",
    )
    parser.add_argument(
        "--check-only",
        action="store_true",
        help="Validate semantic output once without measuring peak memory.",
    )
    parser.add_argument(
        "--list",
        action="store_true",
        help="List benchmark case names without running them.",
    )
    parser.add_argument(
        "--output",
        default="-",
        help="Write JSON to this path instead of standard output.",
    )
    parser.add_argument(
        "--repeat",
        default=3,
        type=int,
        help="Number of isolated runtime samples per case (default: 3).",
    )
    parser.add_argument("--_worker", choices=list(CASES_BY_NAME), help=argparse.SUPPRESS)
    parser.add_argument(
        "--_mode",
        choices=("memory", "runtime"),
        default="runtime",
        help=argparse.SUPPRESS,
    )
    args = parser.parse_args(argv)
    if args.repeat < 1:
        parser.error("--repeat must be at least 1")
    return args


def main(argv=None):
    args = _parse_args(argv)
    if args._worker:
        result = _worker(CASES_BY_NAME[args._worker], args._mode)
        _write_output(result, "-")
        return 0
    if args.list:
        for case in CASES:
            sys.stdout.write(case.name + "\n")
        return 0

    selected_cases = (
        [CASES_BY_NAME[name] for name in args.cases]
        if args.cases
        else list(CASES)
    )
    result = _run(selected_cases, args.repeat, args.check_only)
    _write_output(result, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
