import logging
log = logging.getLogger(__name__)

from .registry import Registry
from .cache import create_cache, mapping_cache_statistics, normalize_cache_limits
from .exceptions import (
    InvalidEncryptionObjectError,
    NavigationException,
    ParseException,
    UnsupportedEncryptionError,
)
from .parsers import RegistryPDFParser
from .page_tree import PageTreeIndex
from .attachments import _find_attachments, _find_portfolio
from .forms import _find_form
from .index import PersistentIndex
from .input import RandomAccessInput
from .securityhandler import normalize_password, security_handler_factory
from .safety import normalize_safety_limits
from .signatures import _find_signatures
from .types import (
    IndirectObject, Stream, Array, Dictionary, IndirectReference,
    Page, clear_resolved_object_caches, obj_factory,
)
from .types.native import HexString
from .utils import cached_property, decode_pdf_text_string, from_pdf_datetime


class PDFDocument(object):
    """
    Represents PDF document structure

    :param fobj: file-like object: binary file descriptor, BytesIO stream etc.
    :param index: Optional PersistentIndex sidecar. Loading is read-only;
                  saving is explicit with save_index.
    :param password: Optional. Password to access PDF content, as ``str`` or as already encoded ``bytes`` (used exactly as given).
        A ``str`` is encoded as the encryption revision requires (Latin-1 for revisions 2 to 4, SASLprep and UTF-8 for
        revision 5), with the UTF-8 form of earlier releases as a fallback.
        ``None`` and the default empty string mean no password. Ignored for unencrypted PDFs.
        Any other type raises :class:`TypeError`.
    :param cache_limits: Optional :class:`pdfreader.CacheLimits`. Defaults to
                        unlimited caches for backward compatibility.
    :param limits: Optional :class:`pdfreader.SafetyLimits` bounding the work
                   spent on hostile or damaged files. Defaults to
                   ``SafetyLimits()``; see :doc:`/safety-limits`.
    :param use_mmap: If true, use a memory map for eligible local regular
                     files. The complete file is snapshotted once into a
                     private in-memory mapping (it does not reduce memory;
                     files over 256 MiB are not snapshotted); benchmark this
                     tradeoff for the target workload. Defaults to false; ineligible inputs fall back
                     to ordinary seek/read I/O.

    """
    #: contains PDF file header data
    header = None
    #: contains PDF file trailer data
    trailer = None
    #: references to document's Catalog instance
    root = None

    def __init__(
        self, fobj, password='', cache_limits=None, index=None, use_mmap=False,
        limits=None
    ):
        """ Constructor method
        """
        normalize_password(password)  # a wrong type or an unencodable str fails before the file is read
        if index is not None and not isinstance(index, PersistentIndex):
            raise TypeError("index must be a PersistentIndex")
        self.limits = normalize_safety_limits(limits)
        self._persistent_index = index
        self._input = RandomAccessInput(fobj, use_mmap=use_mmap)
        self._closed = False
        try:
            index_data = (
                index.load(self._input.fileobj) if index is not None else None
            )
            self._persistent_index_fingerprint = (
                index._last_fingerprint if index is not None else None
            )
            self.cache_limits = normalize_cache_limits(cache_limits)
            self._cache_resolved_children = all(
                getattr(self.cache_limits, name) is None
                for name in ('resolved_objects', 'registry_objects')
            )
            self.registry = Registry(
                self.cache_limits.registry_objects, self.limits.max_nesting_depth
            )
            self._resolved_objects = create_cache(
                self.cache_limits.resolved_objects
            )

            self.parser = RegistryPDFParser(
                self._input.fileobj,
                self.registry,
                index_data=index_data,
                limits=self.limits,
            )
            self.header = self.parser.header
            self.trailer = self.parser.trailer

            encryption = self.encrypt
            if encryption is not None and not isinstance(encryption, Dictionary):
                raise InvalidEncryptionObjectError(
                    "The PDF encryption dictionary is malformed.",
                    recovery_action="repair the encryption dictionary or use another PDF",
                )

            encryption_filter = (
                encryption.get("Filter") if encryption is not None else None
            )
            if encryption is not None and encryption_filter != "Standard":
                raise UnsupportedEncryptionError(
                    "PDF encryption handler {!r} is not supported.".format(
                        encryption_filter
                    ),
                    filter=str(encryption_filter),
                    recovery_action="open the PDF with the Standard encryption handler",
                )

            if encryption is not None:
                sec_handler = security_handler_factory(
                    self.trailer.id, encryption, password
                )
                self.parser.set_security_handler(sec_handler)
                encrypt_ref = self.trailer.encrypt
                if isinstance(encrypt_ref, IndirectReference):
                    # strings in the Encrypt dictionary are never encrypted
                    self.parser.unencrypted_object_ids = frozenset(
                        [(encrypt_ref.num, encrypt_ref.gen)]
                    )

            try:
                root_reference = self.trailer.root
            except (AttributeError, KeyError) as error:
                raise ParseException(
                    "The PDF trailer does not contain a valid root reference.",
                    recovery_action="repair the trailer or use another PDF",
                ) from error
            if not isinstance(root_reference, IndirectReference):
                raise ParseException(
                    "The PDF trailer does not contain a valid root reference.",
                    recovery_action="repair the trailer or use another PDF",
                )
            self.root = self.obj_by_ref(root_reference)
            self._page_tree_index = PageTreeIndex(self)
            if index_data is not None and index_data.page_sources is not None:
                self._page_tree_index.restore(index_data.page_sources)
        except BaseException:
            try:
                self.close()
            except Exception:
                log.exception("Failed to close PDF input after parser error")
            raise

    @property
    def recovery(self):
        """
        What the parser repaired to read this file, as data.

        A :class:`~pdfreader.safety.RecoveryReport`: empty (false) for a well-formed
        file, otherwise one :class:`~pdfreader.safety.RecoveryEvent` per repair
        (rebuilt cross-reference data, objects found by scanning, objects
        read as null). Lookups made later, while pages are read, add to it.
        See :doc:`/malformed-pdfs`.
        """
        return self.parser.recovery

    def save_index(self, index=None):
        """Explicitly publish a validated sidecar for this document."""
        index = self._persistent_index if index is None else index
        if not isinstance(index, PersistentIndex):
            raise TypeError("index must be a PersistentIndex")
        index.save(self)

    def __enter__(self):
        return self

    def __exit__(self, type, value, traceback):
        self.close()

    @property
    def closed(self):
        return self._closed

    def close(self):
        """Release input resources owned by this document.

        Caller-owned file-like inputs remain open. Paths and memory maps are
        owned by the document and are closed here.
        """
        if not self._closed:
            self._closed = True
            self._input.close()

    def _check_open(self):
        if self._closed:
            raise NavigationException(
                "The document is closed; open it again to read pages "
                "or metadata",
                recovery_action="keep the document open while using it",
            )

    @cached_property
    def encrypt(self):
        """
        Document's Encrypt dictionary (if present)

        :return: dict or None
        """
        res = None
        obj = self.trailer.encrypt
        if obj:
            res = self.locate_encrypt_by_ref(obj) if isinstance(obj, IndirectReference) else obj
        return res

    #: nesting depth of :meth:`build` with ``lazy=False`` below which references
    #: are left unresolved (a chain of references can be arbitrarily long)
    max_build_depth = 200

    def build(self, obj, visited=None, lazy=True):
        """
        Resolves all indirect references for the object.

        With ``lazy=False`` the result is a deep copy: cached objects are never
        modified. A reference that leads back to an object being built (a
        ``/Parent`` pointing at a page tree node, a self-referencing array...)
        and any reference nested deeper than :attr:`max_build_depth` is left as
        an :class:`~pdfreader.types.native.IndirectReference`.

        :param obj: an object from the document
        :type obj: one of supported PDF types

        :param lazy: don't resolve subsequent  indirect references if True (default).
        :type lazy: bool

        :param visited: Shouldn't be used. Internal param containing already resolved objects
                        to not fall into infinite loops
        """
        if not lazy:
            active = set(
                (ref.num, ref.gen) for ref in (visited or ())
                if isinstance(ref, IndirectReference)
            )
            return self._build_eager(obj, active, {}, 0)

        if isinstance(obj, IndirectReference):
            return self.obj_by_ref(obj)
        if isinstance(obj, (Array, Dictionary, Stream)):
            obj = obj_factory(self, obj)
        elif isinstance(obj, IndirectObject):
            # normally this shouldn't happen, but ponentially we can build it
            log.warning("Attempt to build an indirect object. Possibly a bug.")
            obj = self.build(obj.val, visited, lazy)
        return obj

    def _build_eager(self, obj, active, done, depth):
        """ Copy of ``obj`` with the references resolved. ``active`` holds the references and
            the ``id()`` of the containers being built, ``done`` the finished references. """
        if isinstance(obj, IndirectReference):
            key = (obj.num, obj.gen)
            if key in done:
                return done[key]
            if key in active or depth >= self.max_build_depth:
                return obj
            active.add(key)
            try:
                result = self._build_eager(self.obj_by_ref(obj), active, done, depth + 1)
            finally:
                active.discard(key)
            done[key] = result
            return result
        if isinstance(obj, IndirectObject):
            log.warning("Attempt to build an indirect object. Possibly a bug.")
            return self._build_eager(obj.val, active, done, depth)
        if not isinstance(obj, (Array, Dictionary, Stream)):
            return obj

        identity = id(obj)
        if identity in active:
            return obj
        active.add(identity)
        try:
            if isinstance(obj, Array):
                # the raw items: iterating an ArrayBasedObject resolves them one by one
                items = [
                    self._build_eager(item, active, done, depth + 1)
                    for item in list.__iter__(obj)
                ]
                return items
            if isinstance(obj, Dictionary):
                items = {
                    k: self._build_eager(v, active, done, depth + 1)
                    for k, v in dict.items(obj)
                }
                return obj_factory(self, items)
            items = {
                k: self._build_eager(v, active, done, depth + 1)
                for k, v in obj.dictionary.items()
            }
            return obj_factory(self, Stream(items, obj.stream, obj.declared_length))
        finally:
            active.discard(identity)

    def locate_object(self, num, gen):
        return self.parser.locate_object(num, gen)

    def obj_by_ref(self, objref):
        key = objref.num, objref.gen
        if isinstance(self._resolved_objects, dict):
            if key not in self._resolved_objects:
                obj = self.parser.locate_object(objref.num, objref.gen)
                self._resolved_objects[key] = obj_factory(self, obj)
            return self._resolved_objects[key]
        try:
            return self._resolved_objects[key]
        except KeyError:
            obj = self.parser.locate_object(objref.num, objref.gen)
            obj = obj_factory(self, obj)
            self._resolved_objects[key] = obj
            return obj

    def _page_tree_obj_by_ref(self, objref):
        """Resolve page-tree nodes canonically without retaining pages."""
        key = objref.num, objref.gen
        if isinstance(self._resolved_objects, dict):
            if key in self._resolved_objects:
                obj = self._resolved_objects[key]
                if not isinstance(obj, Page):
                    return obj
                del self._resolved_objects[key]
        else:
            try:
                obj = self._resolved_objects[key]
            except KeyError:
                pass
            else:
                if not isinstance(obj, Page):
                    return obj
                del self._resolved_objects[key]

        obj = obj_factory(
            self, self.parser.locate_object(objref.num, objref.gen)
        )
        if not isinstance(obj, Page):
            self._resolved_objects[key] = obj
        return obj

    @property
    def cache_statistics(self):
        """Return document-local cache sizes, limits, and counters."""
        return {
            "resolved_objects": mapping_cache_statistics(
                self._resolved_objects
            ),
            "registry_objects": self.registry.cache_statistics,
            "object_streams": self.registry.object_stream_stats,
        }

    def clear_caches(self):
        """Release resolved objects while preserving lookup metadata.

        Objects requested after clearing are reloaded from compact xref,
        object-stream, or recorded offset metadata.
        """
        self._page_tree_index.clear_cache()
        roots = [self.root]
        for mapping in (
            self._resolved_objects,
            self.registry.known_indirect_objects,
        ):
            roots.extend(mapping[key] for key in list(mapping))
        visited = set()
        for root in roots:
            clear_resolved_object_caches(root, visited)
        self._resolved_objects.clear()
        self.registry.clear_cache()

    def locate_encrypt_by_ref(self, objref):
        """ Locates Encrypt object by ref from a stream-style xref.
            In some cases for encrypted files this reference is missing from Xref table
            but the indirect object comes right before the xref stream.
        """
        num, gen = objref.num, objref.gen
        registry = self.parser.registry
        # Registration, not truthiness, tells whether a lookup found the
        # object: a registered null, empty dictionary, 0, ... is a valid value.
        for lookup in (
            self.parser.locate_object_in_registry,
            self.parser.locate_object_by_xref,
            self.parser.locate_backwards_from_trailer,
        ):
            obj = lookup(num, gen)
            if registry.is_registered(num, gen):
                return obj_factory(self, obj)

        return obj_factory(self, self.parser.locate_object(num, gen))

    def deep_obj_by_ref(self, obj, maxdepth=100):
        counter = maxdepth
        while isinstance(obj, IndirectObject) and counter:
            obj = self.obj_by_ref(obj)
            counter -= 1

        if isinstance(obj, IndirectObject):
            raise ValueError("Max reference depth exceeded")
        return obj

    def pages(self):
        """
        Yields document pages one by one.

        :return:  :class:`~pdfreader.types.objects.Page` generator.
        :raises NavigationException: if the document is closed.
        """
        self._check_open()
        return self._page_tree_index.pages()

    def page(self, number):
        """Return a page by its one-based number.

        :raises IndexError: if *number* does not identify a document page.
        :raises TypeError: if *number* is not an integer (``bool`` included).
        :raises NavigationException: if the document is closed.
        """
        return self._page_tree_index.page(number)

    def invalidate_page_tree(self):
        """Discard navigation state after mutating the document page tree."""
        self._page_tree_index.invalidate()

    @property
    def page_tree_statistics(self):
        """Return counters describing progressive page-tree discovery."""
        return self._page_tree_index.statistics()

    @property
    def metadata(self):
        """
        Returns document metadata from file's trailer info dict

        :return: dict, if metadata exists `None` otherwise.
        :raises NavigationException: if the document is closed.
        """
        self._check_open()
        info = self.trailer.info
        if isinstance(info, IndirectReference):
            res = self.locate_object(info.num, info.gen)
        else:
            res = info
        if not isinstance(res, Dictionary):
            # a missing, null or otherwise malformed /Info has no metadata
            return None
        res = dict(res)
        for k, v in res.items():
            if isinstance(v, (bytes, HexString)):
                res[k] = decode_pdf_text_string(v)
                if k in ('CreationDate', 'ModDate'):
                    try:
                        res[k] = from_pdf_datetime(res[k])
                    except (ValueError, TypeError):
                        pass
        return res

    @property
    def signatures(self):
        """
        Signed digital signature fields and document timestamps, as stored.

        Returns a new list of :class:`~pdfreader.signatures.Signature` each time,
        in AcroForm field order followed by signatures that only the catalog
        ``/Perms`` entry refers to. Unsigned signature fields are not listed.
        Nothing is verified: see :doc:`/signatures`.

        :return: list, empty when the document has no signatures.
        :raises NavigationException: if the document is closed.
        """
        self._check_open()
        return _find_signatures(self)

    @property
    def form(self):
        """
        The interactive form (the catalog ``/AcroForm``) as stored, read-only.

        Returns a new :class:`~pdfreader.forms.AcroForm` each time, or ``None``
        when the catalog has no ``/AcroForm`` dictionary. These are interactive
        fields, not Form XObjects (reusable page content). Nothing is filled,
        validated or rendered: see :doc:`/forms`.

        :raises NavigationException: if the document is closed.
        """
        self._check_open()
        return _find_form(self)

    @property
    def form_fields(self):
        """
        The terminal interactive form fields, as stored, read-only.

        Shortcut for ``document.form.fields`` as a new list of
        :class:`~pdfreader.forms.FormField`; empty when the document has no
        interactive form. See :attr:`form` and :doc:`/forms`.

        :raises NavigationException: if the document is closed.
        """
        form = self.form
        return list(form.fields) if form is not None else []

    @property
    def attachments(self):
        """
        Embedded files, as stored, read-only: nothing is decoded or written.

        Returns a new :class:`~pdfreader.attachments.AttachmentList` (a ``list``
        of :class:`~pdfreader.attachments.Attachment`) each time. It covers the
        catalog ``/EmbeddedFiles`` name tree, file attachment annotations and
        ``/AF`` associated files of the catalog, pages and annotations. A file
        specification found in several places is listed once. External file
        specifications (no embedded data) are listed too. The bytes of a file
        are decoded only by :meth:`~pdfreader.attachments.Attachment.read`: see
        :doc:`/attachments`.

        :return: list, empty when the document has no attachments.
        :raises NavigationException: if the document is closed.
        """
        self._check_open()
        return _find_attachments(self)

    @property
    def portfolio(self):
        """
        The portfolio (the catalog ``/Collection``) settings as stored, read-only.

        Returns a new :class:`~pdfreader.attachments.Portfolio`, or ``None`` when
        the catalog has no ``/Collection`` dictionary. The files of a portfolio are
        in :attr:`attachments`; their per-file values are in
        :attr:`Attachment.collection_item <pdfreader.attachments.Attachment.collection_item>`.

        :raises NavigationException: if the document is closed.
        """
        self._check_open()
        return _find_portfolio(self)


if __name__ == "__main__":
    import doctest
    doctest.testmod()
