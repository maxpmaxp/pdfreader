
"""Public exception hierarchy for failures caused by PDF input."""


class PDFException(Exception):
    """Base class for errors raised while reading or interpreting a PDF.

    The optional context fields contain only bounded, structured diagnostic
    values. They are deliberately kept separate from the human-readable
    message so callers can log or route an error without parsing text.
    """

    def __init__(self, message=None, page=None, object_ref=None,
                 operator=None, filter=None, resource=None,
                 recovery_action=None):
        self.page = page
        self.object_ref = self._normalize_object_ref(object_ref)
        self.operator = operator
        self.filter = filter
        self.resource = resource
        self.recovery_action = recovery_action
        self.context = {}
        for name in (
            "page", "object_ref", "operator", "filter", "resource",
            "recovery_action",
        ):
            value = getattr(self, name)
            if value is not None:
                self.context[name] = value

        if message is None:
            super(PDFException, self).__init__()
        else:
            super(PDFException, self).__init__(message)

    @staticmethod
    def _normalize_object_ref(object_ref):
        if object_ref is None:
            return None
        if hasattr(object_ref, "num") and hasattr(object_ref, "gen"):
            object_ref = (object_ref.num, object_ref.gen)
        elif isinstance(object_ref, list):
            object_ref = tuple(object_ref)
        if not isinstance(object_ref, tuple) or len(object_ref) != 2:
            raise TypeError("object_ref must be a (number, generation) pair")
        if not all(isinstance(value, int) for value in object_ref):
            raise TypeError("object_ref must contain integer values")
        return object_ref

    def add_context(self, **values):
        """Add missing diagnostic fields without changing the error text."""
        for name, value in values.items():
            if name not in (
                "page", "object_ref", "operator", "filter", "resource",
                "recovery_action",
            ):
                raise TypeError("unsupported PDF exception context: {}".format(name))
            if name == "object_ref":
                value = self._normalize_object_ref(value)
            if getattr(self, name) is None and value is not None:
                setattr(self, name, value)
                self.context[name] = value
        return self


class ParseException(PDFException, ValueError):
    """Base class for failures while parsing PDF structure."""


class ParserException(ParseException):
    """Malformed PDF syntax or structure.

    This is retained as the legacy exception for parser failures.
    """


class TokenNotFound(ParserException):
    """A required PDF token was not found."""


class EOFException(ParseException):
    """The PDF ended before the requested structure was complete."""


class BufferReadError(ParseException, TypeError):
    """A parser read ran past the start or end of the PDF input.

    This was previously a bare ``TypeError``; it still is one, so existing
    ``except TypeError`` handlers keep working, but it is now also a
    :class:`PDFException` so callers can catch every malformed-input failure
    with one clause.
    """


class FilterException(PDFException, ValueError):
    """A stream filter could not be applied."""


class UnsupportedFilterError(FilterException, NotImplementedError):
    """The PDF uses a stream filter with no available decoder."""


class InvalidFilterError(FilterException, TypeError):
    """The PDF has an invalid stream filter definition."""


class EncryptionException(PDFException, ValueError):
    """An encrypted PDF cannot be opened or decrypted."""


class UnsupportedEncryptionError(EncryptionException):
    """The PDF uses an unsupported encryption version or method."""


class InvalidPasswordError(EncryptionException):
    """The supplied password cannot authenticate the encrypted PDF."""


class InvalidEncryptionObjectError(EncryptionException, TypeError):
    """An object has a type that the active encryption handler cannot decrypt."""


class NavigationException(PDFException):
    """A requested page or navigation target is unavailable."""


class ResourceException(PDFException):
    """A page or form resource dictionary is malformed or unusable."""


class ExtractionException(PDFException, ValueError):
    """Page-content interpretation or extraction failed."""
