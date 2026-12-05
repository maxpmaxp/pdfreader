import copy
import logging

from ..pillow import PILImageMixin
from .native import IndirectObject, IndirectReference, Stream, Dictionary, Array

_log = logging.getLogger(__name__)

_INTERNALS = frozenset(('doc', '_cache', 'dictionary', 'stream', 'declared_length'))
_NOT_PICKLABLE = (
    "{} objects belong to an open PDFDocument and cannot be pickled; "
    "copy.copy() and copy.deepcopy() work and share the document"
)


def _retain_resolved_children(doc, source=None, resolved=None):
    if getattr(doc, '_cache_resolved_children', True):
        limits = getattr(doc, 'cache_limits', None)
        return limits is None or limits.pages is None \
            or not isinstance(resolved, Page)
    limits = getattr(doc, 'cache_limits', None)
    return limits is not None and limits.pages is not None \
        and isinstance(resolved, PageTreeNode) \
        and not isinstance(source, IndirectReference)


def clear_resolved_object_caches(obj, visited=None):
    """Clear wrapper-local resolved children without resolving new values."""
    if visited is None:
        visited = set()
    identity = id(obj)
    if identity in visited:
        return
    visited.add(identity)

    if isinstance(obj, (StreamBasedObject, DictBasedObject)):
        cached = list(obj._cache.values())
        obj._cache.clear()
        for child in cached:
            clear_resolved_object_caches(child, visited)
    elif isinstance(obj, ArrayBasedObject):
        for index in range(len(obj)):
            child = super(ArrayBasedObject, obj).__getitem__(index)
            clear_resolved_object_caches(child, visited)
            source = getattr(child, '_array_source_reference', None)
            if source is not None:
                super(ArrayBasedObject, obj).__setitem__(index, source)


class StartXRef(object):
    """ startxref
        123

        Pseudo object. Can be between indirect objects if any incremental updates.
    """

    def __init__(self, offset):
        self.offset = offset

    def __repr__(self):
        return "<StartXRef: {}>".format(self.offset)

    def __eq__(self, other):
        if not isinstance(other, StartXRef):
            return NotImplemented
        return self.offset == other.offset

    __hash__ = None


class Trailer(object):
    """ trailer
            <<< ... .>>
        endtrailer

        Pseudo object. Can be between indirect objects if any incremental updates.
        """
    def __init__(self, params):
        self.params = params

    def __repr__(self):
        return "<Trailer: {}>".format(self.params)

    def __eq__(self, other):
        if not isinstance(other, Trailer):
            return NotImplemented
        return self.params == other.params

    __hash__ = None


class StreamBasedObject(Stream):
    """ Stream-based object.
        Automatically resolves indirect references on attributes access """

    def __init__(self, doc, stream):
        super(StreamBasedObject, self).__init__(
            stream.dictionary, stream.stream, stream.declared_length)
        self.doc = doc
        self._cache = {}

    @classmethod
    def from_stream(cls, other):
        return cls(other.doc, other)

    def __copy__(self):
        return type(self)(self.doc, Stream(
            dict(self.dictionary), self.stream, self.declared_length))

    def __deepcopy__(self, memo):
        clone = type(self)(self.doc, Stream(
            {"Length": 0}, self.stream, self.declared_length))
        memo[id(self)] = clone  # before the dictionary: it may refer to the stream itself
        clone.dictionary = copy.deepcopy(self.dictionary, memo)
        return clone

    def __reduce__(self):
        raise TypeError(_NOT_PICKLABLE.format(type(self).__name__))

    def __getattr__(self, item):
        if item.startswith('__') or item in _INTERNALS:
            raise AttributeError(item)
        if item in self._cache:
            return self._cache[item]
        source = super(StreamBasedObject, self).__getattr__(item)
        obj = self.doc.build(source, lazy=True)
        if _retain_resolved_children(self.doc, source, obj):
            self._cache[item] = obj
        return obj

    def _filter_entries(self):
        # /Filter, /DecodeParms and the names and values inside them may be indirect references
        return self.Filter, self.DecodeParms


class ArrayBasedObject(Array):
    """Array-based object that resolves nested PDF objects on access.

    It remains a ``list`` subclass. Indexing, slicing, iteration, containment,
    equality, and mutating list methods expose resolved values while untouched
    entries remain lazy.
    """

    def __init__(self, doc, lst):
        self.doc = doc
        super(ArrayBasedObject, self).__init__(lst)

    @staticmethod
    def _needs_build(obj):
        return isinstance(obj, (IndirectObject, IndirectReference, Stream)) \
            or type(obj) in (Array, Dictionary)

    def _item(self, index):
        obj = super(ArrayBasedObject, self).__getitem__(index)
        if self._needs_build(obj):
            source = obj
            obj = self.doc.build(obj, lazy=True)
            if _retain_resolved_children(self.doc, source, obj):
                if isinstance(source, IndirectReference) \
                        and hasattr(obj, 'doc'):
                    obj._array_source_reference = source
                super(ArrayBasedObject, self).__setitem__(index, obj)
        return obj

    def __getitem__(self, item):
        if isinstance(item, slice):
            return [self._item(index) for index in range(*item.indices(len(self)))]
        return self._item(item)

    def __iter__(self):
        index = 0
        while index < len(self):
            yield self._item(index)
            index += 1

    def _resolved(self):
        return list(self)

    def __copy__(self):
        return type(self)(self.doc, list.__iter__(self))

    def __deepcopy__(self, memo):
        clone = type(self)(self.doc, ())
        memo[id(self)] = clone
        for item in list.__iter__(self):
            list.append(clone, copy.deepcopy(item, memo))
        return clone

    def __reduce__(self):
        raise TypeError(_NOT_PICKLABLE.format(type(self).__name__))

    def __reversed__(self):
        return self._reverse_iterator(len(self) - 1)

    def _reverse_iterator(self, index):
        while index >= 0:
            if index >= len(self):
                return
            yield self._item(index)
            index -= 1

    def __add__(self, other):
        if isinstance(other, ArrayBasedObject):
            other = other._resolved()
        return self._resolved() + other

    def __radd__(self, other):
        return other + self._resolved()

    def __mul__(self, count):
        return self._resolved() * count

    def __rmul__(self, count):
        return count * self._resolved()

    def __contains__(self, item):
        return any(obj == item for obj in self)

    def __eq__(self, other):
        if not isinstance(other, list):
            return NotImplemented
        return self._resolved() == list(other)

    def __ne__(self, other):
        result = self.__eq__(other)
        if result is NotImplemented:
            return NotImplemented
        return not result

    def __lt__(self, other):
        if not isinstance(other, list):
            return NotImplemented
        return self._resolved() < list(other)

    def __le__(self, other):
        if not isinstance(other, list):
            return NotImplemented
        return self._resolved() <= list(other)

    def __gt__(self, other):
        if not isinstance(other, list):
            return NotImplemented
        return self._resolved() > list(other)

    def __ge__(self, other):
        if not isinstance(other, list):
            return NotImplemented
        return self._resolved() >= list(other)

    def __repr__(self):
        self._resolved()
        return super(ArrayBasedObject, self).__repr__()

    def count(self, item):
        return sum(obj == item for obj in self)

    def index(self, item, start=0, stop=None):
        if stop is None:
            stop = len(self)
        for index in range(*slice(start, stop).indices(len(self))):
            if self._item(index) == item:
                return index
        raise ValueError("{} is not in list".format(repr(item)))

    def pop(self, index=-1):
        if not self:
            raise IndexError("pop from empty list")
        obj = self._item(index)
        super(ArrayBasedObject, self).__delitem__(index)
        return obj

    def remove(self, item):
        del self[self.index(item)]

    def extend(self, values):
        super(ArrayBasedObject, self).extend(list(values))

    def __iadd__(self, values):
        self.extend(values)
        return self

    def copy(self):
        return self._resolved()

    def sort(self, *args, **kwargs):
        self._resolved()
        return super(ArrayBasedObject, self).sort(*args, **kwargs)


class DictBasedObject(Dictionary):
    """ Dictionary-based object.
        Automatically resolves indirect references on attributes/items access """

    def __init__(self, doc, *args, **kwargs):
        super(DictBasedObject, self).__init__(*args, **kwargs)
        self.doc = doc
        self._cache = {}

    def __getattr__(self, item):
        if item.startswith('__') or item in _INTERNALS:
            raise AttributeError(item)
        return self.get(item)

    def __copy__(self):
        return type(self)(self.doc, dict.items(self))

    def __deepcopy__(self, memo):
        clone = type(self)(self.doc)
        memo[id(self)] = clone
        for key, value in dict.items(self):
            dict.__setitem__(clone, copy.deepcopy(key, memo), copy.deepcopy(value, memo))
        return clone

    def __reduce__(self):
        raise TypeError(_NOT_PICKLABLE.format(type(self).__name__))

    def __getitem__(self, item):
        if item in self._cache:
            return self._cache[item]
        source = super(DictBasedObject, self).__getitem__(item)
        obj = self.doc.build(source, lazy=True)
        if _retain_resolved_children(self.doc, source, obj):
            self._cache[item] = obj
        return obj

    def __setitem__(self, item, value):
        self._cache.pop(item, None)
        super(DictBasedObject, self).__setitem__(item, value)

    def __delitem__(self, item): # real signature unknown
        """ Delete self[key]. """
        self._cache.pop(item, None)
        super(DictBasedObject, self).__delitem__(item)

    def __ior__(self, other):
        self.update(other)
        return self

    def get(self, item, default=None):
        try:
            val = self[item]
        except KeyError:
            val = default
        return val

    # override defaults to build Dictionary values before returning

    def __iter__(self):
        # Defining __iter__ makes dict(obj), {**obj} and dict.update(obj) use
        # keys() and obj[key], i.e. resolved values, instead of copying the
        # raw stored values (indirect references) of the underlying dict.
        return dict.__iter__(self)

    def copy(self):
        """ :return: dict, shallow copy with resolved values (as ``items()``) """
        return dict(self.items())

    def keys(self):
        return [k for k in super(DictBasedObject, self).keys()]

    def values(self):
        return [self[k] for k in super(DictBasedObject, self).keys()]

    def items(self):
        return [(k, self[k]) for k in super(DictBasedObject, self).keys()]

    def clear(self):
        self._cache.clear()
        super(DictBasedObject, self).clear()

    def pop(self, i, *args):
        if len(args) > 1:
            return super(DictBasedObject, self).pop(i, *args)
        if i in self:
            res = self[i]
            self._cache.pop(i, None)
            _ = super(DictBasedObject, self).pop(i)
        else:
            res = super(DictBasedObject, self).pop(i, *args)
        return res

    def popitem(self):
        if not self:
            raise KeyError()
        k = next(iter(super(DictBasedObject, self).keys()))
        return k, self.pop(k)

    def setdefault(self, item, default=None):
        if item not in self:
            self[item] = default
        return self[item]

    def update(self, *args, **kwargs):
        for item, value in dict(*args, **kwargs).items():
            self[item] = value


def obj_factory(doc, obj):
    if isinstance(obj, (StreamBasedObject, ArrayBasedObject, DictBasedObject)):
        return obj

    klass = None
    try:
        if isinstance(obj, Stream):
            if obj.Type == 'XObject':
                klass = XOBJECTS.get(obj.Subtype, XObject)
            else:
                klass = STREAM_BASED_OBJECTS.get(obj.Type, StreamBasedObject)
        elif isinstance(obj, Dictionary):
            klass = DICT_OBJECTS.get(obj.get('Type'), DictBasedObject)
        elif isinstance(obj, list):
            klass = ArrayBasedObject
    except TypeError:
        # /Type or /Subtype is a dictionary or an array (unhashable): not a name
        klass = XObject if isinstance(obj, Stream) and obj.Type == 'XObject' else \
            StreamBasedObject if isinstance(obj, Stream) else DictBasedObject

    return klass(doc, obj) if klass else obj
        

class ObjectStream(StreamBasedObject):
    """ Type = ObjStm
    """
    pass


class Catalog(DictBasedObject):
    """
    Dictionary based object. (Type = Catalog)
    See PDF 1.7 specification `sec. 7.7.2 - DocumentCatalog <https://opensource.adobe.com/dc-acrobat-sdk-docs/standards/pdfstandards/pdf/PDF32000_2008.pdf#page=71>`_
    """
    pass


class PageTreeNode(DictBasedObject):
    """
        Dictionary based object. (Type = Pages)
        See PDF 1.7 specification `sec. 7.7.3.2 - Page Tree Nodes <https://opensource.adobe.com/dc-acrobat-sdk-docs/standards/pdfstandards/pdf/PDF32000_2008.pdf#page=76>`_
    """

    def pages(self, node=None):
        """
        Yields tree node pages one by one.

        A node reachable twice is visited once, so a ``/Kids`` cycle ends
        instead of looping. Entries that are not dictionaries, and nodes
        whose ``/Kids`` is not an array, are skipped with a logged warning.
        A dictionary with no ``/Type`` is a node when it has ``/Kids`` and a
        page otherwise.

        :return:  :class:`~pdfreader.types.objects.Page` generator.
        """
        if node is None:
            node = self
        seen = {id(node)}
        stack = [self._kids_of(node, seen)]
        while stack:
            try:
                child = next(stack[-1])
            except StopIteration:
                stack.pop()
                continue
            if isinstance(child, Page) or (
                    not isinstance(child, PageTreeNode)
                    and child.get('Kids') is None):
                yield child
            else:
                stack.append(self._kids_of(child, seen))
        return

    @staticmethod
    def _kids_of(node, seen=None):
        """ Generator of the distinct dictionary entries of ``node``'s /Kids """
        kids = node.Kids
        if not isinstance(kids, list):
            if kids is not None:
                _log.warning("Skipping a page tree node whose /Kids is not an array")
            return
        if seen is None:
            seen = set()
        for index in range(len(kids)):
            raw = list.__getitem__(kids, index)
            child = kids[index]
            if not isinstance(child, DictBasedObject):
                _log.warning("Skipping a page tree entry that is not a dictionary")
                continue
            if not isinstance(raw, IndirectReference):
                # an entry resolved earlier remembers the reference it came from
                raw = child.__dict__.get('_array_source_reference')
            key = (raw.num, raw.gen) if isinstance(raw, IndirectReference) else id(child)
            if key in seen:
                continue
            seen.add(key)
            yield child


class Page(DictBasedObject):
    """
    Dictionary based Page object. (Type = Page)
    See PDF 1.7 specification `sec. 7.7.3.3 - Page Objects <https://opensource.adobe.com/dc-acrobat-sdk-docs/standards/pdfstandards/pdf/PDF32000_2008.pdf#page=77>`_
    """


class XObject(StreamBasedObject):
    """
    Stream based XObject object. (Type = XObject)
    See PDF 1.7 specification `sec. 8.8 - External Objects <https://opensource.adobe.com/dc-acrobat-sdk-docs/standards/pdfstandards/pdf/PDF32000_2008.pdf#page=201>`_
    """


class CMap(StreamBasedObject):
    """ Type = CMap
    """


class Metadata(StreamBasedObject):
    """ Type = Metadata
        Subtype = XML
    """


class Image(PILImageMixin, XObject):
    """
    Stream based XObject object. (Type = XObject, Subtype = Image)
    See PDF 1.7 specification `sec. 8.9 - Images <https://opensource.adobe.com/dc-acrobat-sdk-docs/standards/pdfstandards/pdf/PDF32000_2008.pdf#page=203>`_
    """


class Form(XObject):
    """
    Stream based XObject object. (Type = XObject, Subtype = Form)
    See PDF 1.7 specification `sec. 8.10 - Form XObjects <https://opensource.adobe.com/dc-acrobat-sdk-docs/standards/pdfstandards/pdf/PDF32000_2008.pdf#page=217>`_
    """

    stream_content = XObject.filtered


class Group(XObject):
    """ Type = XObject
        Subtype = Group
    """


class OCG(DictBasedObject):
    """ Type = OCG
        Optional Content Group
    """


class OCMD(DictBasedObject):
    """ Type = OCMD
        Optional Content Membership Directory
    """


class Font(DictBasedObject):
    """ Type = Font
    """


class Encoding(DictBasedObject):
    """ Type = Encoding
    """


class CIDFont(DictBasedObject):
    """ Type = CIDFont
    """


class FontDescriptior(DictBasedObject):
    """ Type = FontDescriptor
    """


class Halftone(DictBasedObject):
    """ Type = Halftone
    """


class Outlines(DictBasedObject):
    """ Type = Outlines
    """


class Collection(DictBasedObject):
    """ Type = Collection
    """


class CollectionField(DictBasedObject):
    """ Type = CollectionField
    """


class CollectionSort(DictBasedObject):
    """ Type = CollectionSort
    """


class CollectionSchema(DictBasedObject):
    """ Type = CollectionSchema
    """


class PageLabel(DictBasedObject):
    """ Type = PageLabel
    """


class Bread(DictBasedObject):
    """ Type = Bread
    """


class Thread(DictBasedObject):
    """ Type = Thread
    """


class Trans(DictBasedObject):
    """ Type = Trans
    """


class NavNode(DictBasedObject):
    """ Type = NavNode
    """


class Annot(DictBasedObject):
    """ Type = Annot
    """


class Border(DictBasedObject):
    """ Type = Border
    """


class Action(DictBasedObject):
    """ Type = Action
    """


class Sig(DictBasedObject):
    """ Type = Sig
    """


class SigRef(DictBasedObject):
    """ Type = SigRef
    """


class TransformParams(DictBasedObject):
    """ Type = TransformParams
    """


class Requirement(DictBasedObject):
    """ Type = Requirement
    """


class ReqHandler(DictBasedObject):
    """ Type = ReqHandler
    """


class Rendition(DictBasedObject):
    """ Type = Rendition
    """


class MediaCriteria(DictBasedObject):
    """ Type = MediaCriteria
    """


class MinBitDepth(DictBasedObject):
    """ Type = MinBitDepth
    """


class MinScreenSize(DictBasedObject):
    """ Type = MinScreenSize
    """


class MediaClip(DictBasedObject):
    """ Type = MediaClip
    """


class MediaPermissions(DictBasedObject):
    """ Type = MediaPermissions
    """


class MediaDuration(DictBasedObject):
    """ Type = MediaDuration
    """


class MediaScreenParams(DictBasedObject):
    """ Type = MediaScreenParams
    """


class FWParams(DictBasedObject):
    """ Type = FWParams
    """


class MediaOffset(DictBasedObject):
    """ Type = MediaOffset
    """

class Timespan(DictBasedObject):
    """ Type = Timespan
    """


class MediaPlayers(DictBasedObject):
    """ Type = MediaPlayers
    """


class MediaPlayerInfo(DictBasedObject):
    """ Type = MediaPlayerInfo
    """


class SoftwareIdentifier(DictBasedObject):
    """ Type = SoftwareIdentifier
    """


class Sound(DictBasedObject):
    """ Type = Sound
    """


class SlideShow(DictBasedObject):
    """ Type = SlideShow
    """


class LastModified(DictBasedObject):
    """ Type = LastModified
    """


class StructTreeRoot(DictBasedObject):
    """ Type = StructTreeRoot
    """


class StructElem(DictBasedObject):
    """ Type = StructElem
    """


class MCR(DictBasedObject):
    """ Type = MCR
        Marked Content Reference
    """


class OBJR(DictBasedObject):
    """ Type = OBJR
        Object Reference
    """


STREAM_BASED_OBJECTS = {
    'ObjStm': ObjectStream,
    'XObject': XObject,
    'CMap': CMap,
    'Metadata': Metadata
}

XOBJECTS = {'Image': Image,
            'Form': Form,
            'Group': Group} 

DICT_OBJECTS = {
    'Catalog': Catalog,
    'Pages': PageTreeNode,
    'Page': Page,
    'OCG': OCG,
    'OCMD': OCMD,
    'Font': Font,
    'Encoding': Encoding,
    'CIDFont': CIDFont,
    'FontDescriptor': FontDescriptior,
    'Halftone': Halftone,
    'Outlines': Outlines,
    'Collection': Collection,
    'CollectionField': CollectionField,
    'CollectionSort': CollectionSort,
    'CollectionSchema': CollectionSchema,
    'PageLabel': PageLabel,
    'Bread': Bread,
    'Thread': Thread,
    'Trans': Trans,
    'NavNode': NavNode,
    'Annot': Annot,
    'Border': Border,
    'Action': Action,
    'Sig': Sig,
    'SigRef': SigRef,
    'TransformParams': TransformParams,
    'Requirement': Requirement,
    'ReqHandler': ReqHandler,
    'Rendition': Rendition,
    'MediaCriteria': MediaCriteria,
    'MinBitDepth': MinBitDepth,
    'MinScreenSize': MinScreenSize,
    'MediaClip': MediaClip,
    'MediaPermissions': MediaPermissions,
    'MediaDuration': MediaDuration,
    'MediaScreenParams': MediaScreenParams,
    'FWParams': FWParams,
    'MediaOffset': MediaOffset,
    'Timespan': Timespan,
    'MediaPlayers': MediaPlayers,
    'MediaPlayerInfo': MediaPlayerInfo,
    'SoftwareIdentifier': SoftwareIdentifier,
    'Sound': Sound,
    'SlideShow': SlideShow,
    'LastModified': LastModified,
    'StructTreeRoot': StructTreeRoot,
    'StructElem': StructElem,
    'MCR': MCR,
    'OBJR': OBJR
}
