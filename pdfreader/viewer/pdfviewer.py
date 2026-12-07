import logging
import warnings
log = logging.getLogger(__name__)

from ..cache import create_cache, mapping_cache_statistics, normalize_cache_limits
from ..document import PDFDocument
from ..exceptions import NavigationException
from ..types.content import Operator, InlineImage
from ..types.objects import StreamBasedObject, clear_resolved_object_caches
from .graphicsstate import GraphicsStateStack, GraphicsState
from ..intent import DEFAULT_EXTRACTION_INTENT
from .resources import Resources


class PageDoesNotExist(NavigationException, ValueError):
    """Raised by viewers when navigation targets a non-existing page.

    ``ValueError`` remains a base class for compatibility with existing
    callers.
    """

    def __init__(self, page=None):
        message = None if page is None else "Page {} does not exist.".format(page)
        super(PageDoesNotExist, self).__init__(
            message,
            page=page,
            recovery_action="choose a page number within the document",
        )
        self.args = () if page is None else (page,)

    def __str__(self):
        if self.page is None:
            return ""
        return "Page {} does not exist.".format(self.page)


class CanvasIterator(object):
    """ Iterator of canvases for all pages """

    def __init__(self, viewer):
        self.viewer = viewer
        self.last_page_reached = False

    def __iter__(self):
        return self

    def __next__(self):
        if self.last_page_reached:
            raise StopIteration()
        self.viewer.render()
        canvas = self.viewer.canvas.copy()
        try:
            self.viewer.next()
        except PageDoesNotExist:
            self.last_page_reached = True
        return canvas


class PagesIterator(object):
    """ Iterator of document pages """

    def __init__(self, viewer):
        self.viewer = viewer
        self.last_page_reached = False

    def __iter__(self):
        return self

    def __next__(self):
        if self.last_page_reached:
            raise StopIteration()
        page = self.viewer.current_page
        try:
            self.viewer.next()
        except PageDoesNotExist:
            self.last_page_reached = True
        return page


class ContextualViewer(object):
    """ PDF viewer that operates with predefined context: bytes stream, resources and graphical state stack """
    parser_class = None
    operator_flow = ('before', 'on', 'after')
    canvas_class = None
    graphics_state_stack_class = GraphicsStateStack

    # custom Operator.name to handler name mapping to handle non-pythonic names like T*
    # for example:
    #
    # operators_aliases = {'T*': 'Tstar'}
    #
    # def on_Tstar(self, op):
    #     ...

    operators_aliases = {}

    def __init__(self, stream, resources, gss, extraction_intent=None):
        self.canvas = self.canvas_class()
        self.gss = gss
        self.resources = resources
        self.stream = stream
        self._extraction_intent = extraction_intent
        self.on_document_load()

    @property
    def extraction_intent(self):
        return self._extraction_intent or DEFAULT_EXTRACTION_INTENT

    def get_handler_name(self, obj, stage):
        name = stage
        if isinstance(obj, Operator):
            opname = self.operators_aliases.get(obj.name, obj.name)
            name = "{stage}_{opname}".format(opname=opname, stage=stage)
        elif isinstance(obj, InlineImage):
            name = "{stage}_inline_image".format(stage=stage)
        else:
            log.debug("Unexpected content object type {}".format(type(obj)))
        return name

    def get_resources(self):
        return self.resources

    def notify(self, obj):
        """
        Handlers call order:
            1. before_handler(obj)

            2. Specific handlers calls:
              - InlineImage objects: before_inline_image -> on_inline_image -> after_inline_image
              - Operator objects:
                    * _before_<name>_ -> _on_<name>_ -> _after_<name>_

            3. after_handler(obj)
        """
        self.before_handler(obj)
        for stage in self.operator_flow:
            name = self.get_handler_name(obj, stage)
            if name:
                handler = getattr(self, name, None)
                if handler and callable(handler):
                    handler(obj)
        self.after_handler(obj)

    def render(self):
        """ Renders current page onto current canvas by interpreting content stream(s) commands.
            Charnges: graphical state, canvas.
        """
        if self.stream is None:
            raise NavigationException(
                "Page content is unavailable after an interrupted state "
                "restore. Call navigate() to reload the page."
            )
        parser = self.parser_class(self.stream)
        for obj in parser.objects():
            self.notify(obj)

    # Events

    def on_document_load(self):
        pass


    # default stream object handlers
    def before_handler(self, obj):
        pass

    def after_handler(self, obj):
        pass

    # Graphics State commands
    def on_q(self, obj):
        """ Save graphics state """
        self.gss.save_state()

    def on_Q(self, obj):
        """ Restore graphics state """
        self.gss.restore_state()

    def on_cm(self, obj):
        """ Modify current transformation matrix """
        self.gss.state.CTM = obj.args  # supposed to be an array

    def on_w(self, obj):
        """ Modify current line width """
        self.gss.state.LW = obj.args[0]

    def on_J(self, obj):
        """ Set line cap style """
        self.gss.state.LC = obj.args[0]

    def on_j(self, obj):
        """ Set line join style """
        self.gss.state.LJ = obj.args[0]

    def on_M(self, obj):
        """ Set miter limit """
        self.gss.state.ML = obj.args[0]

    def on_d(self, obj):
        """ Set line dash pattern """
        self.gss.state.D = obj.args  # supposed to be an array

    def on_ri(self, obj):
        """ Set color rendering intent """
        self.gss.state.RI = obj.args[0]

    def on_i(self, obj):
        """ Set flatness tolerance """
        self.gss.state.I = obj.args[0]

    def on_gs(self, obj):
        """ Set graphics state from resources """
        name = obj.args[0]
        state = self.resources.ExtGState.get(name)
        if state:
            self.gss.state.update(GraphicsState(**state))
        else:
            log.debug("Graphics state {} was not found on resources".format(name))

    # *Do* operator state manipulations
    def before_Do(self, op):
        self.gss.save_state()

    def after_Do(self, op):
        self.gss.restore_state()

    # Custom commands events shall be like
    #
    # def before_Tj(self, op):
    #     ...
    #
    # def on_Tj(self, op):
    #     ...
    #
    # def after_Tj(self, op):
    #     ...
    #
    # def on_BX(self, op):
    #     ...
    #
    # def on_EX(self, op):
    #     ...
    #


_NOT_STALE = frozenset()


class PDFViewer(ContextualViewer):
    """ PDF document viewer and navigator  """

    # ``resources`` and ``stream`` are properties so that ``stream_pages`` can
    # rebuild them lazily; see ``_clear_caches``.
    _stale_content = _NOT_STALE
    _resources_value = None
    _stream_value = None

    operators_aliases = {}

    def __init__(
        self, fobj, password='', cache_limits=None, index=None, use_mmap=False,
        limits=None
    ):
        """ Constructor method """
        self.cache_limits = normalize_cache_limits(cache_limits)
        self._pages = create_cache(self.cache_limits.pages)
        self.current_page_number = None
        try:
            self.doc = PDFDocument(
                fobj,
                password=password,
                cache_limits=self.cache_limits,
                index=index,
                use_mmap=use_mmap,
                limits=limits,
            )
            super(PDFViewer, self).__init__(
                None, Resources(), self.graphics_state_stack_class()
            )
        except BaseException:
            if hasattr(self, "doc"):
                self.doc.close()
            raise

    def close(self):
        """Release resources owned by the underlying document."""
        self.doc.close()

    @property
    def closed(self):
        return self.doc.closed

    def __enter__(self):
        return self

    def __exit__(self, type, value, traceback):
        self.close()

    @property
    def metadata(self):
        """
        Returns document metadata from file's trailer info dict

        :return: dict, if metadata exists `None` otherwise.
        """
        return self.doc.metadata

    @property
    def current_page(self):
        """ :return: Current :class:`~pdfreader.types.objects.Page` instance """
        return self._pages[self.current_page_number]

    @property
    def cache_statistics(self):
        """Return document, page, decoder, and canvas cache statistics."""
        result = {
            "document": self.doc.cache_statistics,
            "pages": mapping_cache_statistics(self._pages),
        }
        if hasattr(self, "_decoder_cache"):
            result["decoder"] = self._decoder_cache.statistics
        if hasattr(self, "_canvas_cache"):
            result["canvases"] = mapping_cache_statistics(
                self._canvas_cache
            )
        return result

    def clear_caches(self):
        """Release cached pages, objects, decoders, and canvases.

        The current page wrapper stays usable, but the viewer re-navigates to
        it: the rendered canvas is reset (empty until :meth:`render` is called
        again), and the content stream and resources are rebuilt from the
        current extraction mode. Lookup indexes are kept. Like the rest of the
        viewer, this method is not thread-safe.
        """
        self._clear_caches()

    def _clear_caches(self, defer_content=False):
        """Implement :meth:`clear_caches`.

        With ``defer_content`` the current page is not re-navigated at once:
        the canvas and graphics state are reset, and ``stream`` and
        ``resources`` are rebuilt from the current extraction mode on first
        read (or by the next navigation, which makes the rebuild unnecessary).
        What those attributes then return is what the eager rebuild returns.
        A viewer subclass that overrides ``after_navigate`` is always rebuilt
        eagerly, so its hook still runs.
        """
        current_page = None
        if self.current_page_number in self._pages:
            current_page = self._pages[self.current_page_number]
        self._pages.clear()
        if current_page is not None:
            clear_resolved_object_caches(current_page)
            self._pages[self.current_page_number] = current_page
        self.doc.clear_caches()
        if hasattr(self, "_decoder_cache"):
            self._decoder_cache.clear()
        if hasattr(self, "_canvas_cache"):
            self._canvas_cache.clear()
        if current_page is None:
            return
        if defer_content and self._can_defer_content():
            self._reset_page_state()
            self._defer_page_content()
        else:
            self.after_navigate(self.current_page_number)

    def _can_defer_content(self):
        # The marker holds the function itself, so a copy made by
        # ``functools.wraps`` (same attribute, different function) is no stock hook.
        hook = type(self).after_navigate
        return getattr(hook, "_stock_navigation", None) is hook

    def navigate(self, n):
        """
        Navigates viewer to n-th page of the document.
        Side-effects: clears canvas, resets page resources, resets graphics state

        :param n: page number. The very first page has number 1

        :raises PageDoesNotExist: if there is no n-th page

        """
        if n not in self._pages:
            try:
                self._pages[n] = self.doc.page(n)
            except IndexError:
                raise PageDoesNotExist(n)
        self.before_navigate(n)
        self.current_page_number = n
        self.after_navigate(n)

    def next(self):
        """
        Navigates viewer to the next page of the document.
        Side-effects: clears canvas, resets page resources, resets graphics state

        :raises PageDoesNotExist: if there is no next page

        """
        self.navigate(self.current_page_number + 1)

    def __iter__(self):
        """
        Returns document's canvas iterator.
        """
        return CanvasIterator(self)

    def iter_pages(self):
        """
        Returns document's pages iterator.
        """
        return PagesIterator(self)

    def prev(self):
        """
        Navigates viewer to the previous page of the document.
        Side-effects: clears canvas, resets page resources, resets graphics state

        :raises PageDoesNotExist: if there is no previous page
        """
        self.navigate(self.current_page_number - 1)

    def get_handler_name(self, obj, stage):
        name = stage
        if isinstance(obj, Operator):
            opname = self.operators_aliases.get(obj.name, obj.name)
            name = "{stage}_{opname}".format(opname=opname, stage=stage)
        elif isinstance(obj, InlineImage):
            name = "{stage}_inline_image".format(stage=stage)
        else:
            log.debug("Unexpected content object type {}".format(type(obj)))
        return name

    def get_resources(self):
        if self._extraction_intent is None or self._extraction_intent.full:
            return Resources.from_page(self.current_page)
        return Resources.from_page(
            self.current_page,
            intent=self._extraction_intent,
            lazy=True,
        )

    # Events

    def on_document_load(self):
        super(PDFViewer, self).on_document_load()
        self.current_page_number = 1
        self.navigate(self.current_page_number)

    def before_navigate(self, n):
        pass

    def after_navigate(self, n):
        self._reset_page_state()
        self._load_page_content()

    after_navigate._stock_navigation = after_navigate

    def _reset_page_state(self):
        self.canvas.reset()
        if self.extraction_intent.needs_annotations:
            self.canvas.annotations = self.current_page.Annots
        self.gss = GraphicsStateStack()

    def _load_page_content(self):
        """Build ``resources`` and ``stream`` of the current page."""
        self.resources = self.get_resources()

        # get content stream
        if not self.extraction_intent.needs_content:
            self.stream = b""
            return
        self.stream = self._page_content_stream(self.current_page.Contents)

    def _defer_page_content(self):
        """Drop ``resources`` and ``stream``; rebuild them when first read."""
        self._resources_value = None
        self._stream_value = None
        self._stale_content = frozenset(("resources", "stream"))

    def _rebuild_stale_content(self):
        """Rebuild what ``_defer_page_content`` dropped, as ``after_navigate``."""
        stale = self._stale_content
        resources = self.get_resources()
        if not self.extraction_intent.needs_content:
            content = b""
        else:
            content = self._page_content_stream(self.current_page.Contents)
        if "resources" in stale:
            self._resources_value = resources
        if "stream" in stale:
            self._stream_value = content
        self._stale_content = _NOT_STALE

    @property
    def resources(self):
        """Current page resources. :class:`~pdfreader.viewer.Resources` instance."""
        if "resources" in self._stale_content:
            self._rebuild_stale_content()
        return self._resources_value

    @resources.setter
    def resources(self, value):
        self._stale_content = self._stale_content - {"resources"}
        self._resources_value = value

    @property
    def stream(self):
        """Decoded content stream bytes of the current page."""
        if "stream" in self._stale_content:
            self._rebuild_stale_content()
        return self._stream_value

    @stream.setter
    def stream(self, value):
        self._stale_content = self._stale_content - {"stream"}
        self._stream_value = value

    @staticmethod
    def _page_content_stream(contents):
        """Return the decoded page content bytes for a page ``/Contents`` value.

        ``/Contents`` is optional and a page without it is blank (ISO 32000-1, 7.7.3.3), so
        an absent, null or dangling value gives empty content. Entries of a ``/Contents``
        array that are null, dangling or not streams are skipped.
        """
        if contents is None:
            return b""
        if isinstance(contents, StreamBasedObject):
            return contents.filtered
        if not isinstance(contents, list):
            log.warning("Page /Contents is neither a stream nor an array: ignored")
            return b""
        parts = []
        skipped = 0
        for item in contents:
            if isinstance(item, StreamBasedObject):
                parts.append(item.filtered)
            else:
                skipped += 1
        if skipped:
            # One summary line, not one per entry: an array of a million bad
            # entries must not flood the log.
            log.warning(
                "Page /Contents array: skipped %d entr%s that %s null, dangling or not a stream",
                skipped, "y" if skipped == 1 else "ies", "is" if skipped == 1 else "are",
            )
        # Streams of one page are concatenated as if separated by whitespace
        # (ISO 32000-1, 7.8.2): a token must not run into the next stream and a
        # trailing comment must not swallow its first line.
        return b'\n'.join(parts)

    @property
    def annotations(self):
        """
        Compatibility alias for :attr:`canvas.annotations`.

        This property is deprecated in favor of ``viewer.canvas.annotations``.
        It remains available throughout the 0.3.x release series and will not
        be removed before 0.4.0. Reading it emits a :class:`DeprecationWarning`
        (reported once per call site by the standard warnings filters).

        :getter: Returns the current page annotations, or ``None`` when absent.
                 When the viewer's extraction intent excludes annotations the
                 canvas is not populated, and the value is read lazily from
                 the current page, as in earlier releases.
        """
        warnings.warn(
            "PDFViewer.annotations is deprecated; use "
            "viewer.canvas.annotations instead",
            DeprecationWarning,
            stacklevel=2,
        )
        value = self.canvas.annotations
        if value is None and not self.extraction_intent.needs_annotations:
            return self.current_page.Annots
        return value
