from io import BytesIO
from typing import Any, BinaryIO, Iterator, List, Optional

from PIL.Image import Image as PILImage

from pdfreader import (
    AcroForm,
    Attachment,
    AttachmentCheck,
    AttachmentError,
    AttachmentLimitError,
    AttachmentList,
    AttachmentSource,
    CollectionEntry,
    CollectionField,
    FormField,
    CacheLimits,
    ImageConversionError,
    IndexFormatError,
    PDFDocument,
    PDFException,
    PersistentIndexError,
    Portfolio,
    SimplePDFViewer,
    Signature,
    UnknownGlyphError,
)
from pdfreader.codecs import GlyphDiagnostic, GlyphInfo
from pdfreader.types import (
    IndirectObject,
    IndirectReference,
    Image,
    Name,
    Operator,
    Stream,
    XRefEntry,
)
from pdfreader.viewer import SimpleCanvas


def resolve_glyph(info: GlyphInfo) -> Optional[str]:
    if info.code_hex == "02":
        return "?"
    return None


def inspect_document(stream: BinaryIO) -> None:
    document = PDFDocument(
        stream,
        cache_limits=CacheLimits(pages=2, canvases=2),
    )
    metadata = document.metadata
    if metadata is not None:
        metadata.get("Title")
    for page in document.pages():
        page.MediaBox
    document.page(1)
    document.cache_statistics["resolved_objects"]
    for signature in document.signatures:
        describe_signature(signature)
    form = document.form
    if form is not None:
        describe_form(form)
    for field in document.form_fields:
        describe_field(field)


def describe_signature(signature: Signature) -> Optional[str]:
    if signature.byte_range_valid and not signature.covers_whole_file:
        trailing: Optional[int] = signature.trailing_bytes
        return "{} bytes follow the signed range".format(trailing)
    if signature.has_certificate and signature.signing_time is not None:
        return signature.signing_time.isoformat()
    return signature.name


def describe_form(form: AcroForm) -> Optional[FormField]:
    if form.has_xfa or form.need_appearances:
        return None
    return form.get("applicant.email")


def describe_field(field: FormField) -> Optional[str]:
    if field.field_type == "checkbox" and field.checked:
        return ",".join(field.export_values)
    if field.field_type in ("combo", "list"):
        return ",".join(option.label for option in field.options)
    if field.required and not field.read_only and field.widgets:
        page: Optional[int] = field.widgets[0].page_number
        return "page {}".format(page)
    return field.name if isinstance(field.value, str) else None


def list_attachments(document: PDFDocument) -> Optional[str]:
    found: AttachmentList = document.attachments
    first: Attachment = found[0]
    for item in found:
        if item.has_embedded_data:
            check: AttachmentCheck = item.check(max_bytes=1024)
            data: bytes = item.read(max_bytes=None)
            size: Optional[int] = item.declared_size
            source: AttachmentSource = item.sources[0]
            entry: Optional[CollectionEntry] = item.collection_item[0] if item.collection_item else None
            if check.size_matches is False or size is None or entry is not None or source.kind or data:
                return item.name
    portfolio: Optional[Portfolio] = document.portfolio
    if portfolio is not None:
        field: CollectionField = portfolio.schema[0]
        return field.key
    return None


def extract_text(stream: BinaryIO) -> Iterator[str]:
    viewer = SimplePDFViewer(
        stream,
        collect_glyph_diagnostics=True,
        glyph_resolver=resolve_glyph,
    )
    for canvas in viewer:
        reveal_canvas(canvas)
        yield canvas.text_content
    for diagnostic in viewer.glyph_diagnostics:
        reveal_diagnostic(diagnostic)


def reveal_canvas(canvas: SimpleCanvas) -> None:
    canvas.strings.append(canvas.text_content)
    canvas.forms.get("form")
    canvas.annotations


def reveal_diagnostic(diagnostic: GlyphDiagnostic) -> None:
    diagnostic.code_hex
    diagnostic.page_numbers


def handle_error(error: UnknownGlyphError) -> GlyphInfo:
    return error.glyph


def make_stream() -> BinaryIO:
    return BytesIO(b"%PDF")


def classify_failure(error: Exception) -> str:
    if isinstance(error, IndexFormatError):
        return "index-format"
    if isinstance(error, PersistentIndexError):
        return "index"
    if isinstance(error, ImageConversionError):
        return "image"
    if isinstance(error, AttachmentLimitError):
        return "attachment-limit"
    if isinstance(error, AttachmentError):
        return "attachment"
    if isinstance(error, PDFException):
        return str(error.context)
    return "other"


def is_value_error(error: PersistentIndexError) -> ValueError:
    return error


def inspect_objects(stream: Stream, image: Image, operator: Operator) -> int:
    declared: Any = stream.declared_length
    data: bytes = stream.filtered
    width: Any = image.Width
    pil: PILImage = image.to_Pillow()
    rgba: PILImage = image.to_Pillow(apply_mask=True)
    rgba.size
    pil.size
    name: str = operator.name
    args: List[Any] = operator.args
    ref = IndirectReference(10, 0)
    obj = IndirectObject(ref.num, ref.gen, Name("x"))
    entry = XRefEntry(0, 1, 0, "n")
    return stream.length + len(data) + len(name) + len(args) + entry.offset + obj.id[0]
