import logging
log = logging.getLogger(__name__)
from base64 import b85encode

from pdfreader.constants import DEFAULT_ENCODING

from ..cache import create_cache, normalize_cache_limits
from ..codecs.decoder import Decoder, DecoderCache, default_decoder
from ..exceptions import ExtractionException, PDFException, ResourceException
from ..filters import asciihex, ascii85
from ..parsers.content import ContentParser
from ..types.content import Operator, InlineImage
from ..types.native import HexString, String, Dictionary, Array, Boolean, Name, Decimal, Integer
from ..types.objects import Image, Form
from ..intent import DEFAULT_EXTRACTION_INTENT
from ..utils import pdf_escape_string
from .canvas import SimpleCanvas
from .resources import Resources, _InvalidResourceMap
from .pdfviewer import PDFViewer, ContextualViewer
from ..streaming import StreamingPageIterator

ascii_filters = asciihex.filter_names + ascii85.filter_names

#: Deepest chain of Form XObjects drawn from other Form XObjects that is
#: rendered. A deeper chain raises :class:`~pdfreader.exceptions.ExtractionException`.
MAX_FORM_DEPTH = 32

#: Most Form XObjects rendered inside other forms while one page is rendered.
#: Different names may refer to the same form, so a few small forms can
#: otherwise multiply into a huge amount of work. Exceeding it raises
#: :class:`~pdfreader.exceptions.ExtractionException`.
MAX_NESTED_FORMS = 10000


class _FormContext(object):
    """Where a Form XObject is drawn: the page, resources and forms being rendered."""

    def __init__(self, page, page_number, resources_stack=(), active=(), budget=None):
        self.page = page
        self.page_number = page_number
        # raw resource dictionaries, the highest priority first
        self.resources_stack = tuple(resources_stack)
        # keys of the forms being rendered, outermost first
        self.active = tuple(active)
        # one-element list shared by all forms of a page: forms rendered so far
        self.budget = budget if budget is not None else [0]

    @property
    def depth(self):
        return len(self.active)


class _UnmappedGlyphError(Exception):
    def __init__(self, error):
        self.error = error


def object_to_string(obj):
    if obj is None:
        val = "null"
    elif isinstance(obj, Boolean):
        val = str(obj).lower()
    elif isinstance(obj, Name):
        val = "/" + obj
    elif isinstance(obj, str):
        val = obj
    elif isinstance(obj, (int, Integer, Decimal)):
        val = str(obj)
    elif isinstance(obj, Array):
        val = "[" + " ".join([object_to_string(elm) for elm in obj]) + "]"
    elif isinstance(obj, Dictionary):
        val = "<<" + " ".join(["/{} {}".format(k, object_to_string(v)) for k, v in obj.items()]) + ">>"
    elif isinstance(obj, Operator):
        operands = " ".join([object_to_string(a) for a in obj.args])
        val = "\n{} {}".format(operands, obj.name)
    elif isinstance(obj, InlineImage):
        # Convert bytes to string representation
        # We encode the image with ASCII85 to make it a unicode string
        entries = " ".join(["/{} {}".format(k, object_to_string(v))
                            for k, v in obj.dictionary.items()
                            if k not in ('F', 'Filter')])
        new_filters = obj.Filter if isinstance(obj.Filter, list) else [obj.Filter]
        last_filter = new_filters[0]
        if last_filter in ascii_filters:
            # data stream contains ASCII characters
            content = obj.data
        else:
            # encode binary content with ASCII85Decode to make in human-readable
            new_filters = ["ASCII85Decode"] + new_filters
            content = b85encode(obj.data) + b'~>'

        str_filters = "".join([" /{} ".format(f) for f in new_filters])
        entries += " /Filter [{}]".format(str_filters)
        val = "\nBI\n{entries}\nID\n{content}\nEI".format(entries=entries, content=content.decode('ascii'))
    elif isinstance(obj, bytes):
        log.debug("Binary data. Using default encoding. Possibly arg of unsupported operator: {}".format(repr(bytes)))
        val = obj.decode(DEFAULT_ENCODING, 'replace')
    else:
        raise ExtractionException(
            "Cannot serialize an unsupported page-content object.",
            recovery_action="inspect the page content stream or use raw PDF objects",
        )
    return val


class TextOperatorsMixin(object):

    parser_class = ContentParser
    canvas_class = SimpleCanvas
    operators_aliases = {"'": "apostrophe",
                         '"': "quotation",
                         'T*': "Tstar"}

    @property
    def extraction_intent(self):
        return getattr(self, "_extraction_intent", None) \
            or DEFAULT_EXTRACTION_INTENT

    def __init__(self, *args, **kwargs):
        decoder_cache = kwargs.pop('decoder_cache', None)
        collect_diagnostics = kwargs.pop('collect_glyph_diagnostics', False)
        glyph_resolver = kwargs.pop('glyph_resolver', None)
        unknown_glyph_policy = kwargs.pop(
            'unknown_glyph_policy', 'legacy'
        )
        unknown_glyph_replacement = kwargs.pop(
            'unknown_glyph_replacement', '\ufffd'
        )
        self._diagnostic_page_number = kwargs.pop(
            '_diagnostic_page_number', None
        )
        cache_limits = kwargs.pop('_cache_limits', None)
        cache_limits = normalize_cache_limits(cache_limits)
        self._decoder_cache = decoder_cache if decoder_cache is not None else DecoderCache(
            decoder_limit=cache_limits.decoders,
            cmap_limit=cache_limits.cmaps,
            collect_glyph_diagnostics=collect_diagnostics,
            glyph_resolver=glyph_resolver,
            unknown_glyph_policy=unknown_glyph_policy,
            unknown_glyph_replacement=unknown_glyph_replacement,
        )
        if collect_diagnostics:
            self._decoder_cache.glyph_diagnostics.enabled = True
        super(TextOperatorsMixin, self).__init__(*args, **kwargs)
        self.bracket_commands_stack = [] # one day we may start support BX/EX and MDC.
                                         # BI/EI comes as a part of ContentParser due to inline image object nature
        self._marked_content_stack = []
        self._decoders = self._decoder_cache.decoders

    @property
    def mode(self):
        """ Current interpreter mode reflects the most recent command brackets """
        if self.bracket_commands_stack:
            return self.bracket_commands_stack[-1].name

    @property
    def decoder(self):
        name = self.gss.state.font_name
        if name in self.resources.Font:
            return Decoder(self.resources.Font[name], cache=self._decoder_cache)
        return default_decoder

    @property
    def glyph_diagnostics(self):
        """Document-local unresolved glyph diagnostics.

        Collection is opt-in through ``collect_glyph_diagnostics=True``.
        Nested Form XObjects contribute to this same collection.
        """
        return self._decoder_cache.glyph_diagnostics

    def decode_string(self, s, honor_actual_text=True, operator=None):
        actual_text = self._active_actual_text() if honor_actual_text else None
        if actual_text is not None:
            if actual_text["consumed"]:
                return ""
            actual_text["consumed"] = True
            return actual_text["value"]

        name = self.gss.state.font_name
        page_number = self._diagnostic_page_number
        if page_number is None:
            page_number = getattr(self, 'current_page_number', None)

        try:
            font = self.resources.Font.get(name)
            if font is None:
                decoder = default_decoder
                on_unmapped = None
            else:
                decoder = Decoder(font, cache=self._decoder_cache)
                reference = self.resources.font_reference(name)
                if self._decoder_cache.handles_unmapped:
                    def on_unmapped(raw_code, cid=None, gid=None):
                        try:
                            return self._decoder_cache.resolve_unmapped(
                                font,
                                raw_code,
                                resource_name=name,
                                page_number=page_number,
                                reference=reference,
                                cid=cid,
                                gid=gid,
                            )
                        except Exception as error:
                            raise _UnmappedGlyphError(error)
                else:
                    on_unmapped = None

            if isinstance(s, HexString):
                s = decoder.decode_hexstring(s, on_unmapped=on_unmapped)
            else:
                s = decoder.decode_string(s, on_unmapped=on_unmapped)
            return s
        except _UnmappedGlyphError as error:
            if isinstance(error.error, PDFException):
                error.error.add_context(
                    page=page_number,
                    operator=operator,
                    resource=name,
                )
            raise error.error
        except PDFException as error:
            error.add_context(
                page=page_number,
                operator=operator,
                resource=name,
            )
            raise
        except (AttributeError, KeyError, TypeError, ValueError, UnicodeError) as error:
            raise ResourceException(
                "Unable to decode text using the page font resource.",
                page=page_number,
                operator=operator,
                resource=name,
                recovery_action="check the page font and ToUnicode resources",
            ) from error

    def after_handler(self, obj):
        """ Put object on canvas """
        if self.extraction_intent.needs_text:
            self.canvas.append_text(object_to_string(obj))

    def _decode_operator_string(self, value, operator):
        try:
            return self.decode_string(value)
        except PDFException as error:
            error.add_context(operator=operator)
            raise

    def on_inline_image(self, obj):
        if self.extraction_intent.needs_images:
            if not isinstance(self.resources.ColorSpace, _InvalidResourceMap):
                # to_Pillow() looks named colour spaces up here when it gets no resources
                obj.resources = self.resources
            self.canvas.inline_images.append(obj)

    def on_BT(self, op):
        if self.mode == "BT":
            log.debug("BT operator without enclosing ET. Trying to recover.")
            self.bracket_commands_stack.pop()
        self.bracket_commands_stack.append(op)

    def on_ET(self, op):
        if self.mode != "BT":
            log.debug("ET operator without corresponding BT. Trying to recover.")
        else:
            self.bracket_commands_stack.pop()

    # Text handlers
    def on_Tf(self, op):
        """ Set font name and size """
        self.gss.state.Font = op.args

    def on_Tj(self, op):
        """ Show text string
            Decode it, add on canvas strings and replace operator's argument
        """
        if not self.extraction_intent.needs_text:
            return
        if not op.args:
            log.debug("Operator {} expects a string operand. Ignoring.".format(op.name))
            return
        s = self._decode_operator_string(op.args[0], op.name)
        self.canvas.strings.append(s)
        self.canvas.grouped_strings.append(s)
        op.args = ["({})".format(pdf_escape_string(s))]

    on_apostrophe = on_Tj

    def on_TJ(self, op):
        """ Show one or more text strings.

            Source string fragments remain separate on canvas.strings. The
            decoded fragments from this operator are also joined on
            canvas.grouped_strings. Numeric positioning adjustments do not
            create spaces or grouped entries by themselves.
        """
        if not self.extraction_intent.needs_text:
            return
        arr = op.args[0] if op.args else None
        if not isinstance(arr, list):
            log.debug("Operator {} expects an array operand. Ignoring.".format(op.name))
            return
        strings = []
        for i in range(len(arr)):
            if isinstance(arr[i], (HexString, String)):
                s = self._decode_operator_string(arr[i], op.name)
                self.canvas.strings.append(s)
                strings.append(s)
                arr[i] = "({})".format(pdf_escape_string(s))
        if strings:
            self.canvas.grouped_strings.append("".join(strings))

    def on_quotation(self, op):
        """ Move to the next line, set word and character spacing and show
            text string (``aw ac string "``, ISO 32000-1 9.4.3).

            Records spacing in the graphics state, then shows the string
            exactly like the ``'`` operator.
        """
        if len(op.args) < 3:
            log.debug("Operator \" expects 3 operands, got {}. Ignoring.".format(len(op.args)))
            return
        state = self.gss.state
        state.Tw, state.Tc = op.args[0], op.args[1]
        shown = Operator(op.name, [op.args[2]])
        self.on_Tj(shown)
        if shown.args and shown.args[0] is not op.args[2]:
            op.args = [op.args[0], op.args[1], shown.args[0]]

    def on_Tstar(self, op):
        """ Moves start to the next line.
            Does it make sence to add "\n" to canvas.strings ???
            Do nothing until figure out
        """
        pass

    def _decode_prop_contents(self, op):
        """ Decode content on properties list.
            But doesn't add on canvas strings.
        """
        if not self.extraction_intent.needs_text:
            return
        if len(op.args) < 2:
            log.debug("Operator {} expects 2 operands, got {}. Ignoring.".format(op.name, len(op.args)))
            return
        tag, props = op.args[:2]
        if isinstance(props, dict):
            contents = props.get('Contents')
            if isinstance(contents, bytes):
                try:
                    props['Contents'] = self.decode_string(
                        contents,
                        honor_actual_text=False,
                    )
                except PDFException as error:
                    error.add_context(operator=op.name)
                    raise

    on_DP = _decode_prop_contents

    def on_BDC(self, op):
        if not self.extraction_intent.needs_text:
            return
        if len(op.args) < 2:
            log.debug("Operator BDC expects 2 operands, got {}. Ignoring.".format(len(op.args)))
            self._marked_content_stack.append(None)
            return
        self._decode_prop_contents(op)
        props = op.args[1]
        if isinstance(props, Name):
            props = self.resources.Properties.get(props)
        actual_text = props.get("ActualText") if isinstance(props, dict) else None
        if self._decoder_cache.custom_glyph_handling \
                and isinstance(actual_text, (bytes, HexString)):
            try:
                actual_text = self._decode_actual_text(actual_text)
            except (UnicodeError, ValueError) as error:
                page_number = self._diagnostic_page_number
                if page_number is None:
                    page_number = getattr(self, 'current_page_number', None)
                raise ExtractionException(
                    "Unable to decode ActualText for page content.",
                    page=page_number,
                    operator=op.name,
                    recovery_action="repair the ActualText value or disable custom glyph handling",
                ) from error
        else:
            actual_text = None
        self._marked_content_stack.append(
            None if actual_text is None else {
                "value": actual_text,
                "consumed": False,
            }
        )

    def on_BMC(self, op):
        self._marked_content_stack.append(None)

    def on_EMC(self, op):
        if self._marked_content_stack:
            self._marked_content_stack.pop()
        else:
            log.debug("EMC operator without corresponding BMC or BDC")

    def _active_actual_text(self):
        for frame in reversed(self._marked_content_stack):
            if frame is not None:
                return frame
        return None

    @staticmethod
    def _decode_actual_text(value):
        if isinstance(value, HexString):
            value = value.to_bytes()
        if value.startswith(b"\xfe\xff"):
            return value[2:].decode("utf-16-be")
        if value.startswith(b"\xff\xfe"):
            return value[2:].decode("utf-16-le")
        if value.startswith(b"\xef\xbb\xbf"):
            return value[3:].decode("utf-8")
        return value.decode("PDFDocEncoding")

    # Form XObjects

    def _form_context(self):
        """Return the :class:`_FormContext` of the content this viewer interprets."""
        raise NotImplementedError()

    def on_Do(self, op):
        if not (
            self.extraction_intent.needs_images
            or self.extraction_intent.needs_forms
        ):
            return
        if not op.args:
            log.debug("Operator Do expects an XObject name. Ignoring.")
            return
        name = op.args[0]
        xobj = self.resources.XObject.get(name)
        if not xobj:
            log.debug("Can't locate XObject {}".format(name))
        else:
            if (
                isinstance(xobj, Image)
                and self.extraction_intent.needs_images
            ):
                self.canvas.images[name] = xobj
            elif (
                isinstance(xobj, Form)
                and self.extraction_intent.needs_forms
                and name not in self.canvas.forms
            ):
                canvas = self._render_form(name, xobj)
                if canvas is not None:
                    self.canvas.forms[name] = canvas

    def _render_form(self, name, xobj):
        """Render a Form XObject onto a new canvas.

        Forms may draw other forms. A form that is already being rendered
        (it draws itself, directly or through other forms) is skipped.
        """
        context = self._form_context()
        reference = self.resources.xobject_reference(name)
        key = (reference.num, reference.gen) if reference is not None else id(xobj)
        if key in context.active:
            log.debug("Form XObject {} draws itself. Skipping.".format(name))
            return None
        if context.depth >= MAX_FORM_DEPTH:
            raise ExtractionException(
                "Form XObjects are nested more than {} levels deep.".format(MAX_FORM_DEPTH),
                page=context.page_number,
                operator="Do",
                resource=str(name),
                recovery_action="repair the form XObjects or use another PDF",
            )
        if context.depth:
            context.budget[0] += 1
            if context.budget[0] > MAX_NESTED_FORMS:
                raise ExtractionException(
                    "More than {} Form XObjects are drawn inside other forms.".format(MAX_NESTED_FORMS),
                    page=context.page_number,
                    operator="Do",
                    resource=str(name),
                    recovery_action="repair the form XObjects or use another PDF",
                )

        form_resources = xobj.Resources
        # The form's own resources win; the enclosing ones are the fallback.
        stack = ([form_resources] if form_resources else []) + list(context.resources_stack)
        form_intent = self.extraction_intent.for_form()
        resources = Resources.from_page(
            context.page,
            resources_stack=list(stack),
            intent=form_intent,
            lazy=not form_intent.full,
        )
        subviewer = FormViewer(
            xobj.filtered, resources, self.gss,
            decoder_cache=self._decoder_cache,
            _diagnostic_page_number=context.page_number,
            extraction_intent=form_intent,
            form_context=_FormContext(
                context.page, context.page_number, stack,
                context.active + (key,), context.budget,
            ),
        )
        try:
            subviewer.render()
        except RecursionError as error:
            raise ExtractionException(
                "Form XObjects are nested too deeply for the interpreter recursion limit.",
                page=context.page_number,
                operator="Do",
                resource=str(name),
                recovery_action="repair the form XObjects or use another PDF",
            ) from error
        return subviewer.canvas


class SimplePDFViewer(TextOperatorsMixin, PDFViewer):
    """ Simple PDF document interpreter (viewer).
          - uses :class:`~pdfreader.document.PDFDocument` as document navigation engine
          - renders document page content onto :class:`~pdfreader.viewer.SimpleCanvas`
          - has graphical state

        On initialization automatically navigates to the 1st page.

        :param fobj: file-like object: binary file descriptor, BytesIO stream etc.
        :param password: Optional. Password to access PDF content: ``str`` (encoded as the encryption revision requires, see
                         :class:`~pdfreader.document.PDFDocument`) or ``bytes``;
                         ``None`` means no password.
        :param collect_glyph_diagnostics: Collect unresolved font-code records
                                          without changing extracted text.
                                          Defaults to ``False``.
        :param glyph_resolver: Optional callback receiving a
                               :class:`pdfreader.GlyphInfo` for each genuinely
                               unresolved code. Return a Unicode string to use,
                               or ``None`` to apply the selected policy.
        :param unknown_glyph_policy: Output policy for unresolved codes not
                                     handled by ``glyph_resolver``. One of
                                     ``legacy``, ``diagnose``, ``replace``,
                                     ``escape``, or ``raise``.
        :param unknown_glyph_replacement: String used by the ``replace``
                                          policy. Defaults to ``\ufffd``.
        :param cache_limits: Optional :class:`pdfreader.CacheLimits`. Defaults
                            to unlimited caches for backward compatibility.
        :param use_mmap: If true, use a memory map for eligible local regular
                         files. Defaults to false.
        :param limits: Optional :class:`pdfreader.SafetyLimits`; see
                       :class:`~pdfreader.document.PDFDocument`.

    """

    #: Current page canvas - :class:`~pdfreader.viewer.SimpleCanvas` instance
    canvas = None

    #: Reflects current graphical state. :class:`~pdfreader.viewer.GraphicsStateStack` instance.
    gss = None

    #: Contains current page number
    current_page_number = None

    _form_budget = None

    def __init__(self, *args, **kwargs):
        cache_limits = kwargs.get(
            'cache_limits', args[2] if len(args) > 2 else None
        )
        cache_limits = normalize_cache_limits(cache_limits)
        self._canvas_cache = create_cache(cache_limits.canvases)
        kwargs['_cache_limits'] = cache_limits
        super(SimplePDFViewer, self).__init__(*args, **kwargs)

    def __enter__(self):
        return self

    def __exit__(self, type, value, traceback):
        self.close()

    def _form_context(self):
        if self._form_budget is None:
            self._form_budget = [0]
        return _FormContext(
            self.current_page, self.current_page_number, budget=self._form_budget
        )

    def _reset_rendering(self):
        """Forget what an earlier, possibly failed, rendering left behind."""
        self.canvas.reset()
        if self.extraction_intent.needs_annotations:
            self.canvas.annotations = self.current_page.Annots
        self.gss = self.graphics_state_stack_class()
        self.bracket_commands_stack = []
        self._marked_content_stack = []
        self._form_budget = None

    def render(self):
        if self.current_page_number not in self._canvas_cache:
            self._reset_rendering()
            super(SimplePDFViewer, self).render()
            self._canvas_cache[self.current_page_number] = self.canvas.copy()
        else:
            self.canvas = self._canvas_cache[self.current_page_number].copy()

    def stream_pages(self, categories=None, start_page=1):
        """Iterate over selected page records with bounded transient state.

        The iterator reuses this viewer's normal interpretation flow but does
        not retain rendered canvases between pages. Returned records contain
        plain JSON-compatible summaries for all categories except the
        explicitly requested ``full_rendering`` canvas snapshot. The caller
        may stop with ``iterator.close()`` or a ``with`` block; the viewer and
        its input remain open.

        The selected categories also guide resource resolution while preserving
        the complete interpretation path for explicit ``full_rendering``.
        """
        return StreamingPageIterator(self, categories, start_page=start_page)

    def after_navigate(self, n):
        self.bracket_commands_stack = []
        self._marked_content_stack = []
        super(SimplePDFViewer, self).after_navigate(n)

    after_navigate._stock_navigation = after_navigate

    def _reset_page_state(self):
        self.bracket_commands_stack = []
        self._marked_content_stack = []
        super(SimplePDFViewer, self)._reset_page_state()


class FormViewer(TextOperatorsMixin, ContextualViewer):
    """ Forms sub-viewer  """

    def __init__(self, *args, **kwargs):
        self._context = kwargs.pop('form_context')
        super(FormViewer, self).__init__(*args, **kwargs)

    def _form_context(self):
        return self._context
