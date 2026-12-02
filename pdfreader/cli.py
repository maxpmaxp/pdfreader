"""Command-line interface for inspecting PDF documents."""

from __future__ import print_function

import argparse
import datetime
import errno
import hashlib
import json
import math
import os
import sys
from decimal import Decimal
from io import BytesIO

from . import __version__
from .types.native import IndirectReference, Stream
from .viewer import PageDoesNotExist, SimplePDFViewer


SCHEMA = "pdfreader.cli"
SCHEMA_VERSION = 2


class CLIError(Exception):
    """An actionable error suitable for a command-line user."""


def _parser():
    parser = argparse.ArgumentParser(
        prog="pdfreader",
        description="Inspect and extract safe summaries from a PDF document.",
    )
    parser.add_argument(
        "input",
        nargs="?",
        default="-",
        help="PDF path, or - to read from standard input (default: -)",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="write the versioned JSON report instead of human-readable text",
    )
    parser.add_argument(
        "--pages",
        metavar="SPEC",
        help="one-based pages to render, such as 1,3-5 (default: all pages)",
    )
    parser.add_argument(
        "--diagnostics",
        action="store_true",
        help="collect unresolved-glyph diagnostics while rendering",
    )
    parser.add_argument(
        "--cache-stats",
        action="store_true",
        help="include document and viewer cache statistics",
    )
    parser.add_argument(
        "-o",
        "--output",
        metavar="PATH",
        default="-",
        help="write the report to PATH, or - for standard output (default: -)",
    )
    parser.add_argument(
        "--version",
        action="version",
        version="%(prog)s {}".format(__version__),
    )
    return parser


def parse_page_selection(spec):
    """Return sorted one-based page numbers from a comma-separated spec."""
    if not spec:
        return None

    pages = set()
    for item in spec.split(","):
        item = item.strip()
        if not item:
            raise CLIError(
                "invalid page selection; use one-based numbers such as 1,3-5"
            )
        if "-" in item:
            parts = item.split("-")
            if len(parts) != 2 or not all(part.strip() for part in parts):
                raise CLIError(
                    "invalid page selection {!r}; use one-based ranges such as 3-5".format(
                        spec
                    )
                )
            try:
                first, last = [int(part.strip()) for part in parts]
            except ValueError:
                raise CLIError(
                    "invalid page selection {!r}; use one-based numbers".format(
                        spec
                    )
                )
            if first < 1 or last < 1 or first > last:
                raise CLIError(
                    "invalid page selection {!r}; ranges must be ascending and positive".format(
                        spec
                    )
                )
            pages.update(range(first, last + 1))
        else:
            try:
                page = int(item)
            except ValueError:
                raise CLIError(
                    "invalid page selection {!r}; use one-based numbers".format(
                        spec
                    )
                )
            if page < 1:
                raise CLIError(
                    "invalid page selection {!r}; page numbers start at 1".format(
                        spec
                    )
                )
            pages.add(page)
    return sorted(pages)


def _binary_reference(value):
    return {
        "type": "bytes",
        "length": len(value),
        "sha256": hashlib.sha256(value).hexdigest(),
    }


def _safe_pdf_value(value, depth=0):
    """Convert public PDF values without exposing arbitrary stream contents."""
    if value is None or isinstance(value, (bool, int, str)):
        return value
    if isinstance(value, float):
        return value if math.isfinite(value) else str(value)
    if isinstance(value, Decimal):
        return str(value)
    if isinstance(value, datetime.datetime):
        return value.isoformat()
    if isinstance(value, datetime.date):
        return value.isoformat()
    if isinstance(value, bytes):
        return _binary_reference(value)
    if isinstance(value, IndirectReference):
        return {
            "type": "indirect_reference",
            "number": value.num,
            "generation": value.gen,
        }
    if isinstance(value, Stream):
        return {
            "type": "stream",
            "length": len(value.stream),
        }
    if depth >= 5:
        return {"type": type(value).__name__}
    if isinstance(value, dict):
        return {
            str(key): _safe_pdf_value(item, depth + 1)
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        return [_safe_pdf_value(item, depth + 1) for item in value]
    return {"type": type(value).__name__}


def _get_pdf_value(obj, key, default=None):
    try:
        return obj.get(key, default)
    except AttributeError:
        return getattr(obj, key, default)


def _safe_uri(value):
    if isinstance(value, bytes):
        try:
            return value.decode("utf-8").rstrip("\x00")
        except UnicodeDecodeError:
            return _binary_reference(value)
    return _safe_pdf_value(value)


def _annotation_summary(annotation):
    summary = {
        "subtype": _safe_pdf_value(_get_pdf_value(annotation, "Subtype")),
        "rect": _safe_pdf_value(_get_pdf_value(annotation, "Rect")),
    }
    action = _get_pdf_value(annotation, "A")
    if action is not None:
        action_summary = {
            "type": _safe_pdf_value(_get_pdf_value(action, "S")),
        }
        uri = _get_pdf_value(action, "URI")
        if uri is not None:
            action_summary["uri"] = _safe_uri(uri)
        destination = _get_pdf_value(action, "D")
        if destination is not None:
            action_summary["destination"] = _safe_pdf_value(destination)
        summary["action"] = action_summary
    destination = _get_pdf_value(annotation, "Dest")
    if destination is not None:
        summary["destination"] = _safe_pdf_value(destination)
    return summary


def _image_summary(image, kind, name=None, index=None):
    if kind == "xobject":
        data = getattr(image, "stream", b"")
    else:
        data = getattr(image, "data", b"")
    if not isinstance(data, bytes):
        data = bytes(data)

    result = {
        "kind": kind,
        "width": _safe_pdf_value(getattr(image, "Width", None)),
        "height": _safe_pdf_value(getattr(image, "Height", None)),
        "bits_per_component": _safe_pdf_value(
            getattr(image, "BitsPerComponent", None)
        ),
        "color_space": _safe_pdf_value(getattr(image, "ColorSpace", None)),
        "filter": _safe_pdf_value(getattr(image, "Filter", None)),
        "image_mask": _safe_pdf_value(getattr(image, "ImageMask", None)),
        "encoded_bytes": len(data),
        "encoded_sha256": hashlib.sha256(data).hexdigest(),
    }
    if name is not None:
        result["name"] = str(name)
    if index is not None:
        result["index"] = index
    return result


def _canvas_summary(canvas):
    images = [
        _image_summary(image, "xobject", name=name)
        for name, image in sorted(
            canvas.images.items(), key=lambda item: str(item[0])
        )
    ]
    inline_images = [
        _image_summary(image, "inline", index=index)
        for index, image in enumerate(canvas.inline_images)
    ]
    forms = [
        dict({"name": str(name)}, **_canvas_summary(form))
        for name, form in sorted(
            canvas.forms.items(), key=lambda item: str(item[0])
        )
    ]
    strings = list(canvas.strings)
    return {
        "text": "".join(strings) + "".join(
            form["text"] for form in forms
        ),
        "strings": strings,
        "grouped_strings": list(canvas.grouped_strings),
        "images": images,
        "inline_images": inline_images,
        "forms": forms,
    }


def _page_summary(viewer, number):
    try:
        viewer.navigate(number)
        viewer.render()
    except PageDoesNotExist:
        raise CLIError("page {} does not exist".format(number))

    canvas = viewer.canvas
    result = _canvas_summary(canvas)
    result["number"] = number
    result["annotations"] = [
        _annotation_summary(annotation)
        for annotation in (canvas.annotations or [])
    ]
    return result


def _page_count(viewer):
    pages = getattr(viewer.doc.root, "Pages", None)
    count = getattr(pages, "Count", None)
    if type(count) is int:
        return count
    return sum(1 for _ in viewer.doc.pages())


def _diagnostic_summary(diagnostic):
    return {
        "font_key": diagnostic.font_key,
        "code_hex": diagnostic.code_hex,
        "font_name": diagnostic.font_name,
        "font_subtype": diagnostic.font_subtype,
        "font_encoding": diagnostic.font_encoding,
        "cid": diagnostic.cid,
        "gid": diagnostic.gid,
        "count": diagnostic.count,
        "resource_names": list(diagnostic.resource_names),
        "page_numbers": list(diagnostic.page_numbers),
        "contexts_truncated": diagnostic.contexts_truncated,
    }


def build_report(stream, selected_pages=None, collect_diagnostics=False,
                 include_cache_statistics=False, input_kind="file"):
    viewer = SimplePDFViewer(
        stream,
        collect_glyph_diagnostics=collect_diagnostics,
    )
    page_count = _page_count(viewer)
    if selected_pages is None:
        selected_pages = list(range(1, page_count + 1))
    invalid_pages = [page for page in selected_pages if page > page_count]
    if invalid_pages:
        raise CLIError(
            "page {} does not exist (document has {} page{})".format(
                invalid_pages[0],
                page_count,
                "" if page_count == 1 else "s",
            )
        )

    pages = [_page_summary(viewer, number) for number in selected_pages]
    header = getattr(viewer.doc, "header", None)
    report = {
        "schema": SCHEMA,
        "schema_version": SCHEMA_VERSION,
        "input": {"kind": input_kind},
        "document": {
            "pdf_version": _safe_pdf_value(getattr(header, "version", None)),
            "page_count": page_count,
            "metadata": _safe_pdf_value(viewer.metadata),
        },
        "selected_pages": selected_pages,
        "pages": pages,
        "diagnostics": (
            [_diagnostic_summary(item) for item in viewer.glyph_diagnostics]
            if collect_diagnostics
            else None
        ),
        "cache_statistics": (
            _safe_pdf_value(viewer.cache_statistics)
            if include_cache_statistics
            else None
        ),
    }
    return report


def _human_value(value):
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    return str(value)


def human_report(report):
    """Render the stable human-readable report."""
    document = report["document"]
    lines = [
        "pdfreader report",
        "PDF version: {}".format(document["pdf_version"] or "unknown"),
        "Pages: {}".format(document["page_count"]),
        "Selected pages: {}".format(
            ", ".join(str(page) for page in report["selected_pages"])
            or "none"
        ),
        "Metadata:",
    ]
    metadata = document["metadata"]
    if metadata:
        for key in sorted(metadata):
            lines.append("  {}: {}".format(key, _human_value(metadata[key])))
    else:
        lines.append("  none")

    for page in report["pages"]:
        lines.extend(["", "Page {}:".format(page["number"]), "Text:"])
        lines.append(page["text"] if page["text"] else "  (none)")
        lines.append("Images:")
        if page["images"]:
            for image in page["images"]:
                lines.append("  {}".format(_human_image(image)))
        else:
            lines.append("  none")
        lines.append("Inline images:")
        if page["inline_images"]:
            for image in page["inline_images"]:
                lines.append("  {}".format(_human_image(image)))
        else:
            lines.append("  none")
        lines.append("Annotations:")
        if page["annotations"]:
            for annotation in page["annotations"]:
                lines.append("  {}".format(_human_annotation(annotation)))
        else:
            lines.append("  none")

    if report["diagnostics"] is not None:
        lines.extend(["", "Diagnostics:"])
        if report["diagnostics"]:
            for diagnostic in report["diagnostics"]:
                lines.append(
                    "  {} {} (count {})".format(
                        diagnostic["font_name"] or diagnostic["font_key"],
                        diagnostic["code_hex"],
                        diagnostic["count"],
                    )
                )
        else:
            lines.append("  none")

    if report["cache_statistics"] is not None:
        lines.extend([
            "",
            "Cache statistics:",
            json.dumps(
                report["cache_statistics"],
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            ),
        ])
    return "\n".join(lines) + "\n"


def _human_image(image):
    label = image.get("name")
    if label is None:
        label = "#{}".format(image.get("index"))
    dimensions = "{}x{}".format(image["width"], image["height"])
    return "{} {} {} ({} bytes, sha256 {})".format(
        image["kind"],
        label,
        dimensions,
        image["encoded_bytes"],
        image["encoded_sha256"],
    )


def _human_annotation(annotation):
    label = annotation.get("subtype") or "annotation"
    action = annotation.get("action") or {}
    if "uri" in action:
        return "{} -> {}".format(label, _human_value(action["uri"]))
    return _human_value(annotation)


def _os_error_message(action, error):
    if error.errno == errno.ENOENT:
        return "{} file does not exist".format(action)
    if error.errno in (errno.EACCES, errno.EPERM):
        return "{} is not accessible".format(action)
    return "{} failed: {}".format(action, os.strerror(error.errno))


def _open_input(path):
    if path == "-":
        try:
            return BytesIO(sys.stdin.buffer.read()), True, "stdin"
        except (IOError, OSError) as error:
            raise CLIError(_os_error_message("reading standard input", error))
    try:
        return open(path, "rb"), True, "file"
    except (IOError, OSError) as error:
        raise CLIError(_os_error_message("opening input", error))


def _ensure_distinct_output(input_path, output_path):
    if input_path == "-" or output_path == "-":
        return
    try:
        input_stat = os.stat(input_path)
        output_stat = os.stat(output_path)
    except OSError as error:
        if error.errno == errno.ENOENT:
            return
        raise CLIError(_os_error_message("checking output", error))
    if (
        input_stat.st_dev == output_stat.st_dev
        and input_stat.st_ino == output_stat.st_ino
    ):
        raise CLIError("output path must differ from the input PDF")


def _write_output(path, content):
    if path == "-":
        try:
            sys.stdout.write(content)
            sys.stdout.flush()
        except (IOError, OSError) as error:
            raise CLIError(_os_error_message("writing standard output", error))
        except UnicodeError:
            raise CLIError("writing standard output failed: text encoding error")
        return
    try:
        with open(path, "w", encoding="utf-8", newline="\n") as output:
            output.write(content)
    except (IOError, OSError) as error:
        raise CLIError(_os_error_message("writing output", error))


def main(argv=None):
    args = _parser().parse_args(argv)
    try:
        selected_pages = parse_page_selection(args.pages)
        stream, should_close, input_kind = _open_input(args.input)
        try:
            report = build_report(
                stream,
                selected_pages=selected_pages,
                collect_diagnostics=args.diagnostics,
                include_cache_statistics=args.cache_stats,
                input_kind=input_kind,
            )
        finally:
            if should_close:
                stream.close()

        if args.json:
            content = json.dumps(
                report,
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
                allow_nan=False,
            ) + "\n"
        else:
            content = human_report(report)
        _ensure_distinct_output(args.input, args.output)
        _write_output(args.output, content)
        return 0
    except CLIError as error:
        print("pdfreader: {}".format(error), file=sys.stderr)
        return 2
    except (IOError, OSError):
        print(
            "pdfreader: unable to read PDF input; check that it is a readable PDF",
            file=sys.stderr,
        )
        return 1
    except Exception:
        print(
            "pdfreader: unable to read PDF input; check the PDF format and retry",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
