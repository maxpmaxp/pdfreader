from .cache import CacheLimits as CacheLimits
from .codecs import (
    GlyphDiagnostic as GlyphDiagnostic,
    GlyphDiagnostics as GlyphDiagnostics,
    GlyphInfo as GlyphInfo,
    UnknownGlyphError as UnknownGlyphError,
    register_pdf_encodings as register_pdf_encodings,
)
from .document import PDFDocument as PDFDocument
from .attachments import (
    Attachment as Attachment,
    AttachmentCheck as AttachmentCheck,
    AttachmentList as AttachmentList,
    AttachmentSource as AttachmentSource,
    CollectionEntry as CollectionEntry,
    CollectionField as CollectionField,
    Portfolio as Portfolio,
)
from .exceptions import (
    AttachmentError as AttachmentError,
    AttachmentLimitError as AttachmentLimitError,
    BufferReadError as BufferReadError,
    EOFException as EOFException,
    EncryptionException as EncryptionException,
    ExtractionException as ExtractionException,
    FilterException as FilterException,
    FilterLimitError as FilterLimitError,
    ImageConversionError as ImageConversionError,
    IndexFormatError as IndexFormatError,
    InvalidEncryptionObjectError as InvalidEncryptionObjectError,
    InvalidFilterError as InvalidFilterError,
    InvalidPasswordError as InvalidPasswordError,
    NavigationException as NavigationException,
    ParseException as ParseException,
    ParserException as ParserException,
    ParserLimitError as ParserLimitError,
    PDFException as PDFException,
    PersistentIndexError as PersistentIndexError,
    ResourceException as ResourceException,
    UnsupportedEncryptionError as UnsupportedEncryptionError,
    UnsupportedFilterError as UnsupportedFilterError,
)
from .forms import (
    AcroForm as AcroForm,
    FormField as FormField,
    FormOption as FormOption,
    FormWidget as FormWidget,
)
from .index import PersistentIndex as PersistentIndex
from .safety import (
    RecoveryEvent as RecoveryEvent,
    RecoveryReport as RecoveryReport,
    SafetyLimits as SafetyLimits,
)
from .streaming import (
    ExtractionCategories as ExtractionCategories,
    StreamingPage as StreamingPage,
    StreamingPageIterator as StreamingPageIterator,
)
from .signatures import Signature as Signature
from .viewer import PageDoesNotExist as PageDoesNotExist
from .viewer import SimplePDFViewer as SimplePDFViewer

__version__: str
version: str
