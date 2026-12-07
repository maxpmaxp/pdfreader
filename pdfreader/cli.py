"""Command-line interface for inspecting PDF documents."""

from __future__ import print_function

import argparse
import datetime
import errno
import hashlib
import json
import logging
import math
import os
import re
import stat
import sys
from decimal import Decimal
from io import BytesIO

from . import __version__
from .exceptions import EncryptionException, InvalidPasswordError, ParserLimitError, PDFException
from .types.native import IndirectReference, Stream
from .types.objects import Page, PageTreeNode
from .viewer import PageDoesNotExist, SimplePDFViewer

log = logging.getLogger(__name__)


SCHEMA = "pdfreader.cli"
SCHEMA_VERSION = 2

#: Process exit statuses (a documented contract, see doc/cli.rst).
EXIT_OK = 0
#: Any read failure that is not classified below.
EXIT_FAILURE = 1
#: Usage error or an I/O problem with the input or output path.
EXIT_USAGE = 2
#: Encrypted PDF: password missing or wrong, or unsupported encryption.
EXIT_ENCRYPTED = 3
#: Malformed, truncated or otherwise unparsable PDF (a PDFException).
EXIT_MALFORMED = 4
#: Standard output was closed by the reader (128 + SIGPIPE, as in shells).
EXIT_BROKEN_PIPE = 141

#: Upper bound for the size of a ``--password-file``.
_MAX_PASSWORD_FILE_BYTES = 64 * 1024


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
    password = parser.add_mutually_exclusive_group()
    password.add_argument(
        "--password",
        metavar="PASSWORD",
        help="user password of an encrypted PDF; WARNING: visible to other "
             "users in process listings and kept in shell history, prefer "
             "--password-file or --password-env",
    )
    password.add_argument(
        "--password-file",
        metavar="PATH",
        help="read the password of an encrypted PDF from PATH (a single "
             "line; the final line ending is ignored)",
    )
    password.add_argument(
        "--password-env",
        metavar="NAME",
        help="read the password of an encrypted PDF from the environment "
             "variable NAME",
    )
    parser.add_argument(
        "-v",
        "--verbose",
        action="count",
        default=0,
        help="show library log messages on standard error (-v: warnings, "
             "-vv: debug)",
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


_PAGE_NUMBER = re.compile(r"[0-9]+\Z")
_SPEC_ECHO_LIMIT = 80


def _echo_spec(spec):
    """Return ``spec`` as a repr, truncated so an error line stays short."""
    if len(spec) > _SPEC_ECHO_LIMIT:
        spec = spec[:_SPEC_ECHO_LIMIT] + "..."
    return repr(spec)


def _parse_page_ranges(spec):
    """Return sorted, merged ``(first, last)`` one-based ranges, or ``None``.

    ``None`` (option not given) selects all pages; an empty specification is
    an error. Only ASCII digits are page numbers. The ranges are never
    expanded here, so a specification such as ``1-999999999`` costs the same as
    ``1-2``.
    """
    if spec is None:
        return None
    echoed = _echo_spec(spec)
    if not spec.strip(" \t"):
        raise CLIError(
            "invalid page selection {}; use one-based numbers such as "
            "1,3-5".format(echoed)
        )

    def number(text):
        text = text.strip(" \t")
        if not _PAGE_NUMBER.match(text):
            raise CLIError(
                "invalid page selection {}; use one-based numbers".format(
                    echoed
                )
            )
        digits = text.lstrip("0")
        if len(digits) > 30:
            # beyond any page count; avoids the interpreter's digit limit
            return 10 ** 30
        return int(digits or "0")

    ranges = []
    for item in spec.split(","):
        item = item.strip(" \t")
        if not item:
            raise CLIError(
                "invalid page selection {}; use one-based numbers such as "
                "1,3-5".format(echoed)
            )
        if "-" in item:
            parts = item.split("-")
            if len(parts) != 2 or not all(part.strip(" \t") for part in parts):
                raise CLIError(
                    "invalid page selection {}; use one-based ranges such as 3-5".format(
                        echoed
                    )
                )
            first, last = [number(part) for part in parts]
            if first < 1 or last < 1 or first > last:
                raise CLIError(
                    "invalid page selection {}; ranges must be ascending and positive".format(
                        echoed
                    )
                )
        else:
            first = last = number(item)
            if first < 1:
                raise CLIError(
                    "invalid page selection {}; page numbers start at 1".format(
                        echoed
                    )
                )
        ranges.append((first, last))

    merged = []
    for first, last in sorted(ranges):
        if merged and first <= merged[-1][1] + 1:
            merged[-1] = (merged[-1][0], max(merged[-1][1], last))
        else:
            merged.append((first, last))
    return merged


def _expand_page_ranges(ranges, page_count):
    """Return the selected pages, rejecting any beyond ``page_count``.

    The check runs on the ranges before anything is expanded, so an absurd
    range is rejected without allocating it.
    """
    for first, last in ranges:
        if last > page_count:
            raise CLIError(
                "page {} does not exist (document has {} page{})".format(
                    max(first, page_count + 1),
                    page_count,
                    "" if page_count == 1 else "s",
                )
            )
    return [
        page for first, last in ranges for page in range(first, last + 1)
    ]


def parse_page_selection(spec):
    """Return sorted one-based page numbers from a comma-separated spec.

    This expands every range; the command itself keeps ranges unexpanded
    until the page count is known.
    """
    ranges = _parse_page_ranges(spec)
    if ranges is None:
        return None
    return [page for first, last in ranges for page in range(first, last + 1)]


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
    if depth >= 5 or isinstance(value, (Page, PageTreeNode)):
        # A resolved page reaches the whole page tree through /Parent and
        # /Kids; never expand it.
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


def _destination_summary(value, depth=0):
    """Summarise a ``/Dest`` or ``/D`` value without expanding pages.

    An explicit
    destination array keeps its shape, for example ``[page, "XYZ", left, top,
    zoom]``, but the page, which the library resolves to the whole page
    dictionary, becomes the page's ``indirect_reference`` object. A named
    destination written as a byte string is decoded when it is valid UTF-8
    (otherwise it stays a ``bytes`` summary). A remote
    destination's integer page index is unchanged. A destination dictionary
    keeps its keys, with ``D`` summarised the same way. Nesting is bounded
    like :func:`_safe_pdf_value`, so a destination dictionary whose ``D`` leads
    back to itself cannot recurse without end.
    """
    if depth >= 5:
        return _safe_pdf_value(value, depth)
    if isinstance(value, dict) and not isinstance(value, (Page, PageTreeNode)):
        return {
            str(key): (
                _destination_summary(item, depth + 1) if key == "D"
                else _safe_pdf_value(item, depth + 1)
            )
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple)):
        if not value:
            return []
        raw = list.__getitem__(value, 0) if isinstance(value, list) else value[0]
        raw = getattr(raw, "_array_source_reference", raw)
        return [_safe_pdf_value(raw)] + [_safe_pdf_value(item) for item in value[1:]]
    return _safe_uri(value)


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
            action_summary["destination"] = _destination_summary(destination)
        summary["action"] = action_summary
    destination = _get_pdf_value(annotation, "Dest")
    if destination is not None:
        summary["destination"] = _destination_summary(destination)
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
    """Number of pages reachable through the page tree.

    The declared root ``/Count`` is not trusted: it may be wrong, negative or
    huge. Pages are counted one at a time, without keeping them.
    """
    count = 0
    try:
        for _ in viewer.doc.pages():
            count += 1
    except ParserLimitError:
        raise
    except PDFException as error:
        log.warning("The page tree is damaged after page %d: %s", count, error)
    return count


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
                 include_cache_statistics=False, input_kind="file",
                 password=None, page_ranges=None):
    options = {"collect_glyph_diagnostics": collect_diagnostics}
    if password is not None:
        options["password"] = password
    viewer = SimplePDFViewer(stream, **options)
    page_count = _page_count(viewer)
    if page_ranges is not None:
        selected_pages = _expand_page_ranges(page_ranges, page_count)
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
        "recovery": viewer.doc.recovery.as_dict(),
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

    recovery = report.get("recovery")
    if recovery and (recovery["events"] or recovery["dropped"]):
        lines.extend(["", "Recovery:"])
        for event in recovery["events"]:
            lines.append("  {}: {}{}{}".format(
                event["kind"],
                event["reason"] or "-",
                " (object {} {})".format(*event["object_ref"]) if event["object_ref"] else "",
                " ({} objects)".format(event["objects"]) if event["objects"] else "",
            ))
        if recovery["dropped"]:
            lines.append("  ... {} more not listed".format(recovery["dropped"]))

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


def _report_error(message):
    """Print ``pdfreader: <message>`` to standard error, if it is open.

    When the process was started with standard error closed ``sys.stderr`` is
    ``None``, and ``print(file=None)`` would write the message to standard
    output, which carries the report.
    """
    stream = sys.stderr
    if stream is None:
        return
    try:
        print("pdfreader: {}".format(message), file=stream)
        stream.flush()
    except (IOError, OSError, ValueError):
        pass


def _open_input(path):
    if path == "-":
        if sys.stdin is None:
            raise CLIError("standard input is closed")
        try:
            return BytesIO(sys.stdin.buffer.read()), True, "stdin"
        except (IOError, OSError) as error:
            raise CLIError(_os_error_message("reading standard input", error))
    try:
        return open(path, "rb"), True, "file"
    except (IOError, OSError) as error:
        raise CLIError(_os_error_message("opening input", error))


def _stdin_stat():
    """Return the ``os.stat_result`` of standard input, or ``None`` when it has
    no descriptor (closed, replaced by a file-like object) or cannot be
    examined."""
    try:
        return os.fstat(sys.stdin.fileno())
    except (AttributeError, OSError, ValueError):
        return None


def _ensure_distinct_output(input_path, output_path):
    if output_path == "-":
        return
    try:
        if input_path == "-":
            input_stat = _stdin_stat()
            if input_stat is None or not stat.S_ISREG(input_stat.st_mode):
                return
        else:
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


class _BrokenPipe(Exception):
    """Standard output was closed by the reader (for example ``| head``)."""


def _is_broken_pipe(error):
    return isinstance(error, BrokenPipeError) or error.errno == errno.EPIPE


def _silence_standard_output():
    """Point stdout at the null device so the interpreter's exit-time flush
    does not report the closed pipe again."""
    try:
        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
    except (AttributeError, OSError, ValueError):
        pass


def _write_output(path, content):
    if path == "-":
        if sys.stdout is None:
            raise CLIError("standard output is closed; use -o to write a file")
        try:
            sys.stdout.write(content)
            sys.stdout.flush()
        except (IOError, OSError) as error:
            if _is_broken_pipe(error):
                raise _BrokenPipe()
            raise CLIError(_os_error_message("writing standard output", error))
        except UnicodeError:
            raise CLIError("writing standard output failed: text encoding error")
        return
    # Encode before opening: opening for writing truncates an existing file.
    try:
        data = content.encode("utf-8")
    except UnicodeError:
        raise CLIError("writing output failed: text encoding error")
    try:
        with open(path, "wb") as output:
            output.write(data)
    except (IOError, OSError) as error:
        if error.errno == errno.ENOENT:
            raise CLIError("output directory does not exist")
        raise CLIError(_os_error_message("writing output", error))


def _read_password(args):
    """Return the password selected on the command line, or ``None``.

    The value is never echoed in messages.
    """
    if args.password is not None:
        return args.password
    if args.password_env is not None:
        value = os.environ.get(args.password_env)
        if value is None:
            raise CLIError("password environment variable is not set")
        return value
    if args.password_file is not None:
        try:
            with open(args.password_file, "rb") as source:
                data = source.read(_MAX_PASSWORD_FILE_BYTES + 1)
        except (IOError, OSError) as error:
            if error.errno == errno.ENOENT:
                raise CLIError("password file does not exist")
            raise CLIError(_os_error_message("reading password file", error))
        if len(data) > _MAX_PASSWORD_FILE_BYTES:
            raise CLIError("password file is too large")
        try:
            text = data.decode("utf-8")
        except UnicodeError:
            raise CLIError("password file must be UTF-8 text")
        # Only the line ending is removed; other whitespace is part of it.
        if text.endswith("\n"):
            text = text[:-1]
            if text.endswith("\r"):
                text = text[:-1]
        if "\n" in text:
            raise CLIError("password file must contain a single line")
        return text
    return None


class _LibraryLogFormatter(logging.Formatter):
    """One-line records; tracebacks only at debug verbosity."""

    def __init__(self, with_traceback):
        super(_LibraryLogFormatter, self).__init__(
            "pdfreader: %(levelname)s: %(message)s"
        )
        self._with_traceback = with_traceback

    def formatException(self, exc_info):
        if self._with_traceback:
            return super(_LibraryLogFormatter, self).formatException(exc_info)
        return ""


class _LibraryLogging(object):
    """Route library log records to a quiet handler for one command run.

    Without ``-v`` the records are dropped instead of reaching Python's
    last-resort handler, so standard error carries only the command's own
    messages. ``-v`` shows warnings and ``-vv`` debug output with tracebacks.
    The ``pdfreader`` logger is restored afterwards because ``main`` can be
    called from other programs.
    """

    def __init__(self, verbosity):
        self.verbosity = verbosity

    def __enter__(self):
        self.logger = logging.getLogger("pdfreader")
        self.saved = (
            list(self.logger.handlers), self.logger.level,
            self.logger.propagate,
        )
        if self.verbosity <= 0:
            handler = logging.NullHandler()
            level = logging.WARNING
        else:
            if sys.stderr is None:
                handler = logging.NullHandler()
            else:
                handler = logging.StreamHandler(sys.stderr)
            handler.setFormatter(_LibraryLogFormatter(self.verbosity > 1))
            level = logging.DEBUG if self.verbosity > 1 else logging.WARNING
        self.logger.handlers = [handler]
        self.logger.setLevel(level)
        self.logger.propagate = False
        return self

    def __exit__(self, *exc_info):
        self.logger.handlers, level, self.logger.propagate = self.saved
        self.logger.setLevel(level)


def _decryption_message(error, password_supplied):
    if isinstance(error, InvalidPasswordError):
        if password_supplied:
            return "the supplied password is incorrect or access is not permitted"
        return (
            "the PDF is encrypted and needs a password; use --password-file "
            "or --password-env"
        )
    return "the PDF uses encryption that cannot be handled"


def main(argv=None):
    args = _parser().parse_args(argv)
    with _LibraryLogging(args.verbose):
        return _run(args)


def _run(args):
    password_supplied = False
    try:
        if args.output == "-" and sys.stdout is None:
            # Fail before reading the PDF, so the cause is not hidden.
            raise CLIError("standard output is closed; use -o to write a file")
        selected_pages = _parse_page_ranges(args.pages)
        password = _read_password(args)
        password_supplied = password is not None
        stream, should_close, input_kind = _open_input(args.input)
        try:
            report = build_report(
                stream,
                collect_diagnostics=args.diagnostics,
                include_cache_statistics=args.cache_stats,
                input_kind=input_kind,
                password=password,
                page_ranges=selected_pages,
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
        return EXIT_OK
    except _BrokenPipe:
        _silence_standard_output()
        return EXIT_BROKEN_PIPE
    except CLIError as error:
        _report_error(str(error))
        return EXIT_USAGE
    except EncryptionException as error:
        _report_error(_decryption_message(error, password_supplied))
        return EXIT_ENCRYPTED
    except ParserLimitError as error:
        _report_error(
            "a safety limit was reached ({}); the PDF is damaged or too large".format(
                error.context.get("resource", "limit")
            )
        )
        return EXIT_MALFORMED
    except PDFException:
        _report_error(
            "the PDF is malformed or damaged and cannot be parsed"
        )
        return EXIT_MALFORMED
    except (IOError, OSError):
        _report_error("unable to read PDF input; check that it is a readable PDF")
        return EXIT_FAILURE
    except Exception:
        _report_error(
            "unable to read PDF input; check the PDF format and retry"
        )
        return EXIT_FAILURE


if __name__ == "__main__":
    raise SystemExit(main())
