class SimpleCanvas(object):
    """ Very simple canvas for PDF viewer: can contain page images (inline and XObject),
        strings, forms and text content.
    """

    #: Shall be dict of  *name* -> :class:`~pdfreader.types.objects.Image` *XObjects* rendered with *do* command
    images = None

    #: Shall be dict of *name* -> :class:`~pdfreader.viewer.SimpleCanvas` built from Form *XObjects*
    #: displayed with *do* command. A form that draws other forms has them on the ``forms``
    #: of its own canvas.
    forms = None

    _text_parts = None

    #: Shall be a list of decoded source string fragments, no PDF commands
    strings = None

    #: Shall be a list of decoded strings grouped by text-showing operator.
    #: Positioning numbers in TJ arrays do not create spaces.
    grouped_strings = None

    #: Shall be the current page annotations, or ``None`` when the page has no
    #: annotations.
    annotations = None

    #: Shall be list of :class:`~pdfreader.types.content.InlineImage`
    #: objects as they appear on page stream (BI/ID/EI operators)
    inline_images = None

    def __init__(self):
        self.reset()

    @property
    def text_content(self):
        """Shall be a meaningful string representation of page content for further usage
        (decoded strings + markdown for example)
        """
        parts = self._text_parts
        if parts is not None and len(parts) > 1:
            # Pieces are joined on demand: appending to one growing string
            # again and again takes quadratic time on long pages.
            parts[:] = ["".join(parts)]
        return parts[0] if parts else None

    @text_content.setter
    def text_content(self, value):
        self._text_parts = None if value is None else [value]

    def append_text(self, text):
        """Add *text* to the end of :attr:`text_content`."""
        if self._text_parts is None:
            self._text_parts = [self.text_content + text]
        else:
            self._text_parts.append(text)

    def reset(self):
        self.images = {}
        self.forms = {}
        self.text_content = ""
        self.inline_images = []
        self.strings = []
        self.grouped_strings = []
        self.annotations = None

    @classmethod
    def fromCanvas(cls, other):
        canvas = SimpleCanvas()
        canvas.images = dict(other.images)
        canvas.forms = dict(other.forms)
        canvas.text_content = other.text_content
        canvas.inline_images = list(other.inline_images)
        canvas.strings = list(other.strings)
        canvas.grouped_strings = list(other.grouped_strings)
        canvas.annotations = other.annotations
        return canvas

    def copy(self):
        """
        >>> canvas = SimpleCanvas()
        >>> other = canvas.copy()
        >>> other is canvas
        False
        >>> isinstance(other.images, dict)
        True
        >>> isinstance(other.forms, dict)
        True
        >>> isinstance(other.text_content, str)
        True
        >>> isinstance(other.inline_images, list)
        True
        >>> isinstance(other.strings, list)
        True
        >>> canvas.grouped_strings.append("Progress Report")
        >>> other = canvas.copy()
        >>> other.grouped_strings
        ['Progress Report']
        >>> other.grouped_strings is canvas.grouped_strings
        False
        >>> canvas.annotations = ["page note"]
        >>> other = canvas.copy()
        >>> other.annotations
        ['page note']
        >>> other.annotations is canvas.annotations
        True
        """
        return self.fromCanvas(self)
