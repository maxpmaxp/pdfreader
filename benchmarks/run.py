#!/usr/bin/env python
import argparse
import gc
import hashlib
import io
import json
import os
import platform
import random
import statistics
import subprocess
import sys
import time
import tracemalloc
from collections import namedtuple
from decimal import Decimal

try:
    from benchmarks.fixtures import (
        FIXTURES,
        RESOURCE_FONT_OBJECTS,
        RESOURCE_XOBJECT_OBJECTS,
        CCITT_IMAGE_OBJECT,
        fixture_bytes,
    )
except ImportError:
    from fixtures import (
        FIXTURES,
        RESOURCE_FONT_OBJECTS,
        RESOURCE_XOBJECT_OBJECTS,
        CCITT_IMAGE_OBJECT,
        fixture_bytes,
    )


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FIXTURE_ROOT = os.path.join(PROJECT_ROOT, "doc", "examples", "pdfs")
EXPECTED_PATH = os.path.join(PROJECT_ROOT, "benchmarks", "expected.json")
SCHEMA_VERSION = 2

if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

Case = namedtuple("Case", "name fixture operation")
CASES = (
    Case("parse_tutorial", "library-annual-report.pdf", "parse"),
    Case("render_tutorial", "library-annual-report.pdf", "render"),
    Case("parse_form", "maple-hollow-registration-packet.pdf", "parse"),
    Case("render_form", "maple-hollow-registration-packet.pdf", "render"),
    Case("initialize_xref_heavy", "generated-xref-heavy.pdf", "initialize"),
    Case("render_large_stream", "generated-large-stream.pdf", "render_selected"),
    Case("enumerate_deep_page_tree", "generated-deep-page-tree.pdf", "enumerate"),
    Case(
        "navigate_deep_page_tree",
        "generated-navigation-page-tree.pdf",
        "navigation",
    ),
    Case("resolve_object_stream", "generated-object-stream.pdf", "object_stream"),
    Case(
        "resolve_full_object_stream",
        "generated-object-stream.pdf",
        "object_stream_all",
    ),
    Case(
        "resolve_bounded_object_stream",
        "generated-object-stream.pdf",
        "object_stream_all_bounded",
    ),
    Case(
        "selective_resource_resolution",
        "generated-selective-resources.pdf",
        "selective_resources",
    ),
    Case("stream_pages_text", "library-annual-report.pdf", "stream_pages"),
    Case("parse_tutorial_mapped", "library-annual-report.pdf", "parse_mmap"),
    Case(
        "reopen_with_persistent_index",
        "generated-deep-page-tree.pdf",
        "persistent_index_reopen",
    ),
    Case("decode_ccitt_group4", "generated-ccitt-group4.pdf", "ccitt_decode"),
)
CASES_BY_NAME = dict((case.name, case) for case in CASES)
EXTERNAL_CASES = (
    Case("external_initialize", "__external__", "initialize"),
    Case("external_enumerate", "__external__", "enumerate"),
    Case("external_render", "__external__", "render"),
    Case("external_render_selected", "__external__", "render_selected"),
    Case("external_random_navigation", "__external__", "random_navigation"),
)
ALL_CASES_BY_NAME = dict(
    (case.name, case) for case in CASES + EXTERNAL_CASES
)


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


def _revision():
    """Return the revision that produced this benchmark result."""
    sha = os.environ.get("BENCHMARK_COMMIT_SHA") or os.environ.get("GITHUB_SHA")
    if not sha:
        try:
            sha = subprocess.check_output(
                ["git", "rev-parse", "HEAD"],
                cwd=PROJECT_ROOT,
                stderr=subprocess.PIPE,
                universal_newlines=True,
            ).strip()
        except (OSError, subprocess.CalledProcessError):
            sha = None
    return {
        "head_sha": os.environ.get("BENCHMARK_HEAD_SHA"),
        "ref": os.environ.get("GITHUB_REF"),
        "sha": sha,
        "workflow_sha": os.environ.get("GITHUB_SHA"),
    }


def _workload(
    selected_cases, repeat, check_only, selected_pages, random_count,
    use_mmap=False,
):
    uses_external = any(
        case.fixture == "__external__" for case in selected_cases
    )
    return {
        "cases": [
            {
                "fixture": case.fixture,
                "name": case.name,
                "operation": case.operation,
            }
            for case in selected_cases
        ],
        "external_pages": list(selected_pages or [1]) if uses_external else None,
        "external_random_count": random_count if uses_external else None,
        "measurement": "semantic-only" if check_only else "runtime-and-memory",
        "repeat": repeat,
        "use_mmap": bool(use_mmap),
        "python_hash_seed": "0",
    }


def _stream_lengths(contents):
    streams = contents if isinstance(contents, list) else [contents]
    return [len(stream.stream) for stream in streams]


def _parse_document(source, use_mmap=False):
    from pdfreader import PDFDocument

    document = PDFDocument(source, use_mmap=use_mmap)
    pages = list(document.pages())
    summary = {
        "header_version": document.header.version,
        "media_boxes": [_canonical(page.MediaBox) for page in pages],
        "page_count": len(pages),
        "stream_lengths": [_stream_lengths(page.Contents) for page in pages],
    }
    return document, pages, summary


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


def _render_document(source, use_mmap=False):
    from pdfreader import SimplePDFViewer

    viewer = SimplePDFViewer(source, use_mmap=use_mmap)
    canvases = list(viewer)
    return viewer, canvases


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
    if case.operation == "stream_pages":
        return {
            "page_count": summary["page_count"],
            "strings": sum(page["strings"] for page in summary["pages"]),
        }

    if case.operation == "ccitt_decode":
        return {
            "decoded_bytes": summary["decoded_bytes"],
            "encoded_bytes": summary["encoded_bytes"],
        }

    if case.operation == "persistent_index_reopen":
        return {
            "index_status": summary["index_status"],
            "page_count": summary["page_count"],
        }

    if case.operation in ("parse", "parse_mmap", "initialize", "enumerate"):
        return {
            "header_version": summary["header_version"],
            "page_count": summary["page_count"],
        }

    if case.operation == "object_stream":
        return {
            "object_stream_objects": summary["object_stream_objects"],
            "selected_ordinals": summary["selected_ordinals"],
        }

    if case.operation in ("object_stream_all", "object_stream_all_bounded"):
        return {
            "first_ordinal": summary["selected_ordinals"][0],
            "last_ordinal": summary["selected_ordinals"][-1],
            "object_stream_objects": summary["object_stream_objects"],
            "resolved_count": len(summary["selected_ordinals"]),
        }

    if case.operation == "selective_resources":
        return dict(summary)

    if case.operation in ("navigation", "random_navigation"):
        return {
            "navigation_count": len(summary["pages"]),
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
    if case.operation == "render_selected":
        totals["page_count"] = summary["page_count"]
        totals["rendered_page_count"] = len(result)
    if case.name == "render_form":
        totals["first_page_fm13_text"] = "".join(
            result[0].forms["Fm13"].strings
        )
    return totals


def _open_source(case, external_path):
    if case.fixture == "__external__":
        return open(external_path, "rb")
    if case.fixture in FIXTURES:
        return io.BytesIO(fixture_bytes(case.fixture))
    return open(os.path.join(FIXTURE_ROOT, case.fixture), "rb")


def _document_statistics(owner):
    document = getattr(owner, "doc", owner)
    registry = document.registry
    statistics_result = {
        "input_mapped": bool(
            getattr(getattr(document, "_input", None), "is_mapped", False)
        ),
        "registry_offsets": len(registry.indirect_object_offsets),
        "registry_objects": len(registry.known_indirect_objects),
        "resolved_objects": len(document._resolved_objects),
        "xref_compressed_entries": sum(
            len(xref.compressed) for xref in document.trailer.xrefs
        ),
        "xref_entries": sum(
            len(xref.free) + len(xref.in_use) + len(xref.compressed)
            for xref in document.trailer.xrefs
        ),
        "xref_sections": len(document.trailer.xrefs),
    }
    statistics_result.update(dict(
        ("object_stream_{}".format(key), value)
        for key, value in getattr(
            registry, "object_stream_stats", {}
        ).items()
    ))
    cache_statistics = getattr(document, "cache_statistics", {})
    for name in ("resolved_objects", "registry_objects"):
        values = cache_statistics.get(name, {})
        for metric in ("max_size", "hits", "misses", "evictions"):
            statistics_result["{}_cache_{}".format(name, metric)] = \
                values.get(metric)
    if hasattr(owner, "_pages"):
        statistics_result["cached_pages"] = len(owner._pages)
        for metric, value in owner.cache_statistics["pages"].items():
            statistics_result["page_cache_{}".format(metric)] = value
    if hasattr(owner, "_canvas_cache"):
        statistics_result["cached_canvases"] = len(owner._canvas_cache)
        for metric, value in owner.cache_statistics["canvases"].items():
            statistics_result["canvas_cache_{}".format(metric)] = value
    if hasattr(owner, "_decoders"):
        statistics_result["cached_decoders"] = len(owner._decoders)
    if hasattr(document, "page_tree_statistics"):
        statistics_result.update(dict(
            ("page_tree_{}".format(key), value)
            for key, value in document.page_tree_statistics.items()
        ))
    return statistics_result


def _initialize_case(source, use_mmap=False):
    from pdfreader import PDFDocument

    started = time.perf_counter()
    document = PDFDocument(source, use_mmap=use_mmap)
    elapsed = time.perf_counter() - started
    summary = {
        "header_version": document.header.version,
        "page_count": int(document.root.Pages.Count),
        "root_type": str(document.root.Type),
    }
    return document, summary, summary, elapsed


def _enumerate_case(source, use_mmap=False):
    from pdfreader import PDFDocument

    document = PDFDocument(source, use_mmap=use_mmap)
    started = time.perf_counter()
    pages = list(document.pages())
    elapsed = time.perf_counter() - started
    summary = {
        "benchmark_pages": [page.get("BenchmarkPage") for page in pages],
        "header_version": document.header.version,
        "media_boxes": [_canonical(page.MediaBox) for page in pages],
        "page_count": len(pages),
    }
    return document, pages, summary, elapsed


def _render_selected_case(source, selected_pages, use_mmap=False):
    from pdfreader import SimplePDFViewer

    viewer = SimplePDFViewer(source, use_mmap=use_mmap)
    page_count = int(viewer.doc.root.Pages.Count)
    canvases = []
    started = time.perf_counter()
    for page_number in selected_pages:
        viewer.navigate(page_number)
        viewer.render()
        canvases.append(viewer._canvas_cache[page_number])
    elapsed = time.perf_counter() - started
    summary_context = {
        "page_count": page_count,
        "page_numbers": list(selected_pages),
    }
    return viewer, canvases, summary_context, elapsed


def _selective_resource_case(source):
    from pdfreader.document import PDFDocument
    from pdfreader.intent import ExtractionIntent
    from pdfreader.viewer.resources import Resources

    data = source.read()
    started = time.perf_counter()

    full_document = PDFDocument(io.BytesIO(data))
    full_page = full_document.page(1)
    Resources.from_page(full_page)
    full_resource_objects = len(
        [
            key for key in full_document._resolved_objects
            if 10 <= key[0] < 10 + RESOURCE_FONT_OBJECTS + RESOURCE_XOBJECT_OBJECTS
        ]
    )
    full_document.close()

    selective_document = PDFDocument(io.BytesIO(data))
    selective_page = selective_document.page(1)
    resources = Resources.from_page(
        selective_page,
        intent=ExtractionIntent.from_categories((ExtractionIntent.TEXT,)),
    )
    resources.Font["F0"]
    selective_resource_objects = len(
        [
            key for key in selective_document._resolved_objects
            if 10 <= key[0] < 10 + RESOURCE_FONT_OBJECTS + RESOURCE_XOBJECT_OBJECTS
        ]
    )
    elapsed = time.perf_counter() - started
    summary = {
        "full_resolved_resource_objects": full_resource_objects,
        "selective_resolved_resource_objects": selective_resource_objects,
        "resolved_object_reduction": (
            full_resource_objects - selective_resource_objects
        ),
    }
    return selective_document, [], summary, elapsed


def _stream_pages_case(source):
    from pdfreader import SimplePDFViewer

    viewer = SimplePDFViewer(source)
    started = time.perf_counter()
    records = list(viewer.stream_pages(categories="text"))
    elapsed = time.perf_counter() - started
    summary = {
        "page_count": len(records),
        "pages": [
            {
                "number": record["page_number"],
                "strings": len(record["text"]["strings"]),
                "text_sha256": _sha256_bytes(
                    record["text"]["content"].encode("utf-8")
                ),
            }
            for record in records
        ],
    }
    return viewer, records, summary, elapsed


def _ccitt_decode_case(source):
    from pdfreader import PDFDocument

    document = PDFDocument(source)
    image = document.locate_object(CCITT_IMAGE_OBJECT, 0)
    started = time.perf_counter()
    decoded = image.filtered
    elapsed = time.perf_counter() - started
    summary = {
        "decoded_bytes": len(decoded),
        "decoded_sha256": _sha256_bytes(decoded),
        "encoded_bytes": len(image.stream),
    }
    return document, [], summary, elapsed


def _persistent_index_reopen_case(source):
    import tempfile

    from pdfreader import PDFDocument, PersistentIndex

    data = source.read()
    with tempfile.TemporaryDirectory() as directory:
        path = os.path.join(directory, "benchmark.pdfreader-index")
        builder = PDFDocument(io.BytesIO(data), index=PersistentIndex(path))
        list(builder.pages())
        builder.save_index()
        builder.close()

        index = PersistentIndex(path)
        started = time.perf_counter()
        document = PDFDocument(io.BytesIO(data), index=index)
        pages = list(document.pages())
        elapsed = time.perf_counter() - started
    summary = {
        "benchmark_pages": [page.get("BenchmarkPage") for page in pages],
        "index_status": index.last_load_status,
        "page_count": len(pages),
    }
    return document, pages, summary, elapsed


def _render_selected_summary(canvases, summary_context):
    return {
        "page_count": summary_context["page_count"],
        "pages": [
            {"number": number, "canvas": _canvas_summary(canvas)}
            for number, canvas in zip(
                summary_context["page_numbers"], canvases
            )
        ],
    }


def _object_stream_case(source, resolve_all=False, use_mmap=False):
    from pdfreader import PDFDocument
    from pdfreader.types import IndirectReference

    document = PDFDocument(source, use_mmap=use_mmap)
    started = time.perf_counter()
    object_stream = document.root.ObjectStream
    if resolve_all:
        numbers = sorted(
            entry.number
            for entry in document.parser.xref_index.values()
            if entry.is_compressed
        )
        generated = [
            document.build(IndirectReference(number, 0), lazy=True)
            for number in numbers
        ]
    else:
        generated = document.root.Generated
    selected_ordinals = [int(item.Ordinal) for item in generated]
    elapsed = time.perf_counter() - started
    summary = {
        "object_stream_objects": int(object_stream.N),
        "selected": [_canonical(dict(item)) for item in generated],
        "selected_ordinals": selected_ordinals,
    }
    return document, generated, summary, elapsed


def _bounded_object_stream_case(source, use_mmap=False):
    from pdfreader import CacheLimits, PDFDocument
    from pdfreader.types import IndirectReference

    document = PDFDocument(
        source,
        cache_limits=CacheLimits(
            resolved_objects=8,
            registry_objects=16,
        ),
        use_mmap=use_mmap,
    )
    numbers = sorted(
        entry.number
        for entry in document.parser.xref_index.values()
        if entry.is_compressed
    )
    selected = []
    selected_ordinals = []
    started = time.perf_counter()
    object_stream = document.root.ObjectStream
    for number in numbers:
        item = document.build(IndirectReference(number, 0), lazy=True)
        selected.append(_canonical(dict(item)))
        selected_ordinals.append(int(item.Ordinal))
    elapsed = time.perf_counter() - started
    summary = {
        "object_stream_objects": int(object_stream.N),
        "selected": selected,
        "selected_ordinals": selected_ordinals,
    }
    return document, selected_ordinals, summary, elapsed


def _random_navigation_case(source, random_count, use_mmap=False):
    from pdfreader import SimplePDFViewer

    viewer = SimplePDFViewer(source, use_mmap=use_mmap)
    page_count = int(viewer.doc.root.Pages.Count)
    generator = random.Random(0)
    targets = [generator.randint(1, page_count) for unused in range(random_count)]
    pages = []
    started = time.perf_counter()
    for page_number in targets:
        viewer.navigate(page_number)
        pages.append(viewer.current_page)
    elapsed = time.perf_counter() - started
    summary = {
        "media_boxes": [_canonical(page.MediaBox) for page in pages],
        "page_count": page_count,
        "pages": targets,
    }
    return viewer, pages, summary, elapsed


def _navigation_case(source, use_mmap=False):
    from pdfreader import SimplePDFViewer

    viewer = SimplePDFViewer(source, use_mmap=use_mmap)
    targets = [200, 100, 200]
    pages = []
    started = time.perf_counter()
    for page_number in targets:
        viewer.navigate(page_number)
        pages.append(viewer.current_page)
    elapsed = time.perf_counter() - started
    summary = {
        "media_boxes": [_canonical(page.MediaBox) for page in pages],
        "page_count": int(viewer.doc.root.Pages.Count),
        "pages": targets,
    }
    return viewer, pages, summary, elapsed


def _execute_case(case, source, selected_pages, random_count, use_mmap=False):
    if case.operation == "parse":
        started = time.perf_counter()
        document, pages, summary = _parse_document(source, use_mmap=use_mmap)
        elapsed = time.perf_counter() - started
        return document, pages, summary, elapsed
    if case.operation == "parse_mmap":
        started = time.perf_counter()
        document, pages, summary = _parse_document(source, use_mmap=True)
        elapsed = time.perf_counter() - started
        return document, pages, summary, elapsed
    if case.operation == "stream_pages":
        return _stream_pages_case(source)
    if case.operation == "persistent_index_reopen":
        return _persistent_index_reopen_case(source)
    if case.operation == "ccitt_decode":
        return _ccitt_decode_case(source)
    if case.operation == "render":
        started = time.perf_counter()
        viewer, canvases = _render_document(source, use_mmap=use_mmap)
        elapsed = time.perf_counter() - started
        return viewer, canvases, None, elapsed
    if case.operation == "initialize":
        return _initialize_case(source, use_mmap=use_mmap)
    if case.operation == "enumerate":
        return _enumerate_case(source, use_mmap=use_mmap)
    if case.operation == "render_selected":
        pages = selected_pages if case.fixture == "__external__" else [1]
        return _render_selected_case(source, pages, use_mmap=use_mmap)
    if case.operation == "object_stream":
        return _object_stream_case(source, use_mmap=use_mmap)
    if case.operation == "object_stream_all":
        return _object_stream_case(source, resolve_all=True, use_mmap=use_mmap)
    if case.operation == "navigation":
        return _navigation_case(source, use_mmap=use_mmap)
    if case.operation == "object_stream_all_bounded":
        return _bounded_object_stream_case(source, use_mmap=use_mmap)
    if case.operation == "selective_resources":
        return _selective_resource_case(source)
    if case.operation == "random_navigation":
        return _random_navigation_case(
            source, random_count, use_mmap=use_mmap
        )
    raise ValueError("Unknown benchmark operation {}".format(case.operation))


def _max_rss_bytes():
    try:
        import resource
    except ImportError:
        return None

    value = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    if sys.platform == "darwin":
        return int(value)
    return int(value * 1024)


def _worker(
    case, mode, external_path=None, selected_pages=None, random_count=20,
    use_mmap=False,
):
    selected_pages = selected_pages or [1]
    gc.collect()
    if mode == "memory":
        tracemalloc.start()
    legacy_started = (
        time.perf_counter() if case.operation in ("parse", "render") else None
    )
    source = None
    owner = None

    try:
        source = _open_source(case, external_path)
        owner, result, summary, elapsed = _execute_case(
            case, source, selected_pages, random_count, use_mmap=use_mmap
        )
        if legacy_started is not None:
            elapsed = time.perf_counter() - legacy_started
        if mode == "memory":
            python_peak_bytes = tracemalloc.get_traced_memory()[1]
            tracemalloc.stop()
            max_rss_bytes = _max_rss_bytes()
        else:
            python_peak_bytes = None
            max_rss_bytes = None
        if summary is None:
            summary = _render_summary(result)
        elif case.operation == "render_selected":
            summary = _render_selected_summary(result, summary)
        facts = _facts(case, result, summary)
        object_statistics = _document_statistics(owner)
    finally:
        if tracemalloc.is_tracing():
            tracemalloc.stop()
        if owner is not None and hasattr(owner, "close"):
            owner.close()
        if source is not None:
            source.close()

    return {
        "facts": facts,
        "max_rss_bytes": max_rss_bytes,
        "object_statistics": object_statistics,
        "python_peak_bytes": python_peak_bytes,
        "seconds": elapsed,
        "semantic_sha256": _semantic_digest(summary),
    }


def _invoke_worker(
    case, mode, external_path=None, selected_pages=None, random_count=20,
    use_mmap=False,
):
    environment = os.environ.copy()
    environment["PYTHONHASHSEED"] = "0"
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    command = [
        sys.executable,
        os.path.abspath(__file__),
        "--_worker",
        case.name,
        "--_mode",
        mode,
    ]
    if external_path:
        command.extend(["--external", external_path])
    if selected_pages:
        command.extend(
            ["--external-pages", ",".join(str(page) for page in selected_pages)]
        )
    command.extend(["--external-random-count", str(random_count)])
    if use_mmap:
        command.append("--use-mmap")
    process = subprocess.Popen(
        command,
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


def _fixture_sha256(case, external_path=None):
    if case.fixture == "__external__":
        return _sha256_file(external_path)
    if case.fixture in FIXTURES:
        return _sha256_bytes(fixture_bytes(case.fixture))
    return _sha256_file(os.path.join(FIXTURE_ROOT, case.fixture))


def _fixture_size(case, external_path=None):
    if case.fixture == "__external__":
        return os.path.getsize(external_path)
    if case.fixture in FIXTURES:
        return len(fixture_bytes(case.fixture))
    return os.path.getsize(os.path.join(FIXTURE_ROOT, case.fixture))


def _verify_fixture(case, expected, external_path=None):
    if case.fixture == "__external__":
        return
    actual = _fixture_sha256(case, external_path)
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


def _verify_result(case, result, expected, reference=None, sample="runtime"):
    if reference is not None:
        result_statistics = result.get("object_statistics", {})
        reference_statistics = reference.get("object_statistics", {})
        result_input_mapped = (
            result_statistics.get("input_mapped")
            if isinstance(result_statistics, dict)
            else None
        )
        reference_input_mapped = (
            reference_statistics.get("input_mapped")
            if isinstance(reference_statistics, dict)
            else None
        )
        if (
            result_input_mapped is not None
            and reference_input_mapped is not None
            and result_input_mapped != reference_input_mapped
        ):
            raise RuntimeError(
                "Input mapping mode changed during {} sample for {}: "
                "expected {!r}, got {!r}".format(
                    sample,
                    case.name,
                    reference_input_mapped,
                    result_input_mapped,
                )
            )
    if case.fixture != "__external__":
        _verify_semantics(case, result, expected)
        return
    if reference is None:
        return
    if result["semantic_sha256"] != reference["semantic_sha256"]:
        raise RuntimeError(
            "External semantic output changed during {} sample for {}".format(
                sample, case.name
            )
        )
    if result["facts"] != reference["facts"]:
        raise RuntimeError(
            "External semantic facts changed during {} sample for {}".format(
                sample, case.name
            )
        )


def _environment(
    selected_cases,
    external_path=None,
    external_sha256=None,
    external_size=None,
    external_pages=None,
    external_random_count=None,
    use_mmap=False,
):
    fixtures = sorted(set(case.fixture for case in selected_cases))
    external_basename = (
        os.path.basename(external_path)
        if "__external__" in fixtures
        else None
    )
    return {
        "external_basename": external_basename,
        "external_pages": list(external_pages or [1]) if external_basename else None,
        "external_random_count": (
            external_random_count if external_basename else None
        ),
        "use_mmap": bool(use_mmap),
        "executable": sys.executable,
        "fixture_sha256": dict(
            (
                "external" if name == "__external__" else name,
                external_sha256
                if name == "__external__" and external_sha256 is not None
                else _fixture_sha256(
                    next(
                        case
                        for case in selected_cases
                        if case.fixture == name
                    ),
                    external_path,
                ),
            )
            for name in fixtures
        ),
        "fixture_size_bytes": dict(
            (
                "external" if name == "__external__" else name,
                external_size
                if name == "__external__" and external_size is not None
                else _fixture_size(
                    next(
                        case
                        for case in selected_cases
                        if case.fixture == name
                    ),
                    external_path,
                ),
            )
            for name in fixtures
        ),
        "implementation": platform.python_implementation(),
        "platform": platform.platform(),
        "python_version": platform.python_version(),
    }


def _run(
    selected_cases,
    repeat,
    check_only,
    external_path=None,
    selected_pages=None,
    random_count=20,
    use_mmap=False,
):
    expected = _load_expected()
    if expected["schema_version"] != SCHEMA_VERSION:
        raise RuntimeError("Unsupported expected-results schema")

    uses_external = any(
        case.fixture == "__external__" for case in selected_cases
    )
    external_sha256 = (
        _sha256_file(external_path) if uses_external else None
    )
    external_size = os.path.getsize(external_path) if uses_external else None

    def verify_external_unchanged():
        if (
            uses_external
            and _sha256_file(external_path) != external_sha256
        ):
            raise RuntimeError("External benchmark input changed during the run")

    results = {}
    for case in selected_cases:
        _verify_fixture(case, expected, external_path)
        fixture_sha256 = (
            external_sha256
            if case.fixture == "__external__"
            else _fixture_sha256(case, external_path)
        )
        runtime_results = []
        for unused_index in range(1 if check_only else repeat):
            verify_external_unchanged()
            result = _invoke_worker(
                case,
                "runtime",
                external_path,
                selected_pages,
                random_count,
                use_mmap,
            )
            verify_external_unchanged()
            reference = runtime_results[0] if runtime_results else None
            _verify_result(case, result, expected, reference)
            runtime_results.append(result)

        entry = {
            "facts": runtime_results[0]["facts"],
            "fixture_sha256": fixture_sha256,
            "median_seconds": statistics.median(
                item["seconds"] for item in runtime_results
            ),
            "object_statistics": runtime_results[0]["object_statistics"],
            "seconds": [item["seconds"] for item in runtime_results],
            "semantic_sha256": runtime_results[0]["semantic_sha256"],
        }
        if not check_only:
            verify_external_unchanged()
            memory_result = _invoke_worker(
                case,
                "memory",
                external_path,
                selected_pages,
                random_count,
                use_mmap,
            )
            verify_external_unchanged()
            _verify_result(
                case, memory_result, expected, runtime_results[0], "memory"
            )
            entry["max_rss_bytes"] = memory_result["max_rss_bytes"]
            entry["python_peak_bytes"] = memory_result["python_peak_bytes"]
        results[case.name] = entry

    verify_external_unchanged()
    return {
        "cases": results,
        "configuration": {
            "check_only": bool(check_only),
            "memory_sample": not check_only,
            "repeat": repeat,
        },
        "environment": _environment(
            selected_cases,
            external_path,
            external_sha256,
            external_size,
            selected_pages,
            random_count,
            use_mmap,
        ),
        "revision": _revision(),
        "schema_version": SCHEMA_VERSION,
        "workload": _workload(
            selected_cases,
            repeat,
            check_only,
            selected_pages,
            random_count,
            use_mmap,
        ),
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
        description="Benchmark pdfreader with deterministic and opt-in fixtures."
    )
    parser.add_argument(
        "--case",
        action="append",
        choices=sorted(ALL_CASES_BY_NAME),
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
    parser.add_argument(
        "--external",
        help="Measure this local PDF without copying or downloading it.",
    )
    parser.add_argument(
        "--external-pages",
        default="1",
        help="Comma-separated page numbers to render (default: 1).",
    )
    parser.add_argument(
        "--external-random-count",
        default=20,
        type=int,
        help="Deterministic random navigation count (default: 20).",
    )
    parser.add_argument(
        "--use-mmap",
        action="store_true",
        help="Opt into mmap for eligible local regular-file inputs.",
    )
    parser.add_argument(
        "--_worker", choices=sorted(ALL_CASES_BY_NAME), help=argparse.SUPPRESS
    )
    parser.add_argument(
        "--_mode",
        choices=("memory", "runtime"),
        default="runtime",
        help=argparse.SUPPRESS,
    )
    args = parser.parse_args(argv)
    if args.repeat < 1:
        parser.error("--repeat must be at least 1")
    if args.external_random_count < 1:
        parser.error("--external-random-count must be at least 1")
    try:
        args.external_pages = [
            int(value) for value in args.external_pages.split(",") if value
        ]
    except ValueError:
        parser.error("--external-pages must contain positive integers")
    if not args.external_pages or any(page < 1 for page in args.external_pages):
        parser.error("--external-pages must contain positive integers")
    selected_names = args.cases or []
    if any(name.startswith("external_") for name in selected_names):
        if not args.external:
            parser.error("external benchmark cases require --external PATH")
    if args.external and not os.path.isfile(args.external):
        parser.error("--external must name an existing file")
    if args.external and args.output != "-":
        output_exists = os.path.exists(args.output)
        same_path = os.path.realpath(args.external) == os.path.realpath(args.output)
        same_file = output_exists and os.path.samefile(args.external, args.output)
        if same_path or same_file:
            parser.error("--output must not replace the external PDF")
    return args


def main(argv=None):
    args = _parse_args(argv)
    if args._worker:
        result = _worker(
            ALL_CASES_BY_NAME[args._worker],
            args._mode,
            args.external,
            args.external_pages,
            args.external_random_count,
            args.use_mmap,
        )
        _write_output(result, "-")
        return 0
    if args.list:
        for case in CASES:
            sys.stdout.write(case.name + "\n")
        for case in EXTERNAL_CASES:
            sys.stdout.write(case.name + " (requires --external PATH)\n")
        return 0

    if args.cases:
        selected_cases = [ALL_CASES_BY_NAME[name] for name in args.cases]
    elif args.external:
        selected_cases = list(EXTERNAL_CASES)
    else:
        selected_cases = list(CASES)
    result = _run(
        selected_cases,
        args.repeat,
        args.check_only,
        args.external,
        args.external_pages,
        args.external_random_count,
        args.use_mmap,
    )
    _write_output(result, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
