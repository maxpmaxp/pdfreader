import logging
log = logging.getLogger(__name__)

from ..types.native import Dictionary, Array, IndirectReference, Name
from ..types.objects import DictBasedObject
from ..types.objects import Page
from ..exceptions import ParserException, ResourceException


class _LazyResourceMap(object):
    """Resolve named resources only when a content handler requests them."""

    def __init__(self, document, values):
        self._document = document
        self._values = values
        self._resolved = {}

    def __bool__(self):
        return bool(self._values)

    __nonzero__ = __bool__

    def __contains__(self, key):
        return key in self._values

    def __len__(self):
        return len(self._values)

    def __iter__(self):
        return iter(self._values)

    def __getitem__(self, key):
        if key in self._resolved:
            return self._resolved[key]
        value = self._values[key]
        if self._document is not None:
            value = self._document.build(value, lazy=True)
        self._resolved[key] = value
        return value

    def get(self, key, default=None):
        try:
            return self[key]
        except KeyError:
            return default

    def keys(self):
        return list(self._values.keys())

    def values(self):
        return [self[key] for key in self._values]

    def items(self):
        return [(key, self[key]) for key in self._values]


class _InvalidResourceMap(object):
    """Defer a selected malformed resource until a handler needs it."""

    def __init__(self, error):
        self._error = error

    def _raise(self):
        raise self._error

    def __bool__(self):
        return True

    __nonzero__ = __bool__

    def __contains__(self, key):
        self._raise()

    def __getitem__(self, key):
        self._raise()

    def get(self, key, default=None):
        self._raise()

    def keys(self):
        self._raise()

    def values(self):
        self._raise()

    def items(self):
        self._raise()


class Resources(object):
    """ Page resources.
        See `sec 7.8.3 Resource Dictionaries <https://opensource.adobe.com/dc-acrobat-sdk-docs/standards/pdfstandards/pdf/PDF32000_2008.pdf#page=82>`_ """
    _fields = ('ExtGState', 'ColorSpace', 'Pattern', 'Shading', 'XObject', 'Font', 'ProcSet', 'Properties')

    def __init__(self, **kwargs):
        self._font_references = kwargs.pop('_font_references', {})
        self._xobject_references = kwargs.pop('_xobject_references', {})
        invalid_resources = kwargs.pop('_invalid_resources', {})

        def resource_value(name, default):
            if name in invalid_resources:
                return _InvalidResourceMap(invalid_resources[name])
            return kwargs.get(name) or default

        self.ExtGState = resource_value('ExtGState', {})
        self.ColorSpace = resource_value('ColorSpace', {})
        self.Pattern = resource_value('Pattern', {})
        self.Shading = resource_value('Shading', {})
        self.XObject = resource_value('XObject', {})
        self.Font = resource_value('Font', {})
        self.ProcSet = kwargs.get('ProcSet') or set() # supposed to be a set predefined procedures names
        self.Properties = resource_value('Properties', {})

    def font_reference(self, name):
        """Return the original indirect reference for a font, if available."""
        return self._font_references.get(name)

    def xobject_reference(self, name):
        """Return the original indirect reference for an XObject, if available."""
        return self._xobject_references.get(name)

    @classmethod
    def from_page(cls, page: Page, resources_stack=None, intent=None, lazy=False):
        """ Creates Resources object from Page instance """

        if intent is not None and not intent.full:
            return cls._from_page_selective(
                page,
                resources_stack,
                intent,
                tolerate_invalid=lazy,
            )

        if lazy:
            return cls._from_page_selective(
                page,
                resources_stack,
                intent,
                tolerate_invalid=True,
            )

        resources_stack = resources_stack or []
        # get current page resources
        node = page
        if node.Resources:
            resources_stack.append(node.Resources)

        # get parent pages tree nodes (Pages objects)
        for node in _ancestors(node):
            if node.Resources:
                resources_stack.append(node.Resources)

        # build resources inheriting from parents if missing
        kwargs = {}
        font_references = {}
        xobject_references = {}
        while resources_stack:
            res = resources_stack.pop()
            try:
                entries = res.items()
            except (AttributeError, TypeError) as error:
                raise ResourceException(
                    "Page resources must be a dictionary.",
                    resource="dictionary",
                    recovery_action="repair the page resource dictionary or use another PDF",
                ) from error
            for entry, dict_or_array in entries:
                if not dict_or_array:
                    continue

                if isinstance(dict_or_array, Dictionary):
                    if entry not in kwargs:
                        kwargs[entry] = {}
                    for k, v in dict_or_array.items():
                        kwargs[entry][k] = v
                        if entry == 'Font':
                            _track_reference(font_references, dict_or_array, k)
                        elif entry == 'XObject':
                            _track_reference(xobject_references, dict_or_array, k)
                elif isinstance(dict_or_array, Array):
                    if entry != 'ProcSet':
                        if entry not in cls._fields:
                            continue
                        raise ResourceException(
                            "PDF resource {!r} must be a dictionary.".format(entry),
                            resource=str(entry),
                            recovery_action="repair the page resource dictionary or use another PDF",
                        )
                    if entry not in kwargs:
                        kwargs[entry] = set()
                    try:
                        for pname in dict_or_array:
                            if isinstance(pname, Name):
                                kwargs[entry].add(pname)
                            else:
                                kwargs[entry].update(pname)
                    except (AttributeError, IndexError, KeyError, TypeError, ValueError) as error:
                        raise ResourceException(
                            "PDF resource {!r} has invalid array values.".format(entry),
                            resource=str(entry),
                            recovery_action="repair the page resource dictionary or use another PDF",
                        ) from error
                else:
                    if entry not in cls._fields:
                        # Ignore unknown extension entries for compatibility
                        # with resource dictionaries that contain keys
                        # pdfreader does not interpret.
                        continue
                    raise ResourceException(
                        "PDF resource {!r} has an unsupported value.".format(entry),
                        resource=str(entry),
                        recovery_action="repair the page resource dictionary or use another PDF",
                    )

        kwargs['_font_references'] = font_references
        kwargs['_xobject_references'] = xobject_references
        return Resources(**kwargs)

    @classmethod
    def _from_page_selective(
        cls,
        page,
        resources_stack,
        intent,
        tolerate_invalid=False,
    ):
        if intent is None or intent.full:
            selected = set(cls._fields)
        elif not intent.resource_fields:
            return cls()
        else:
            selected = intent.resource_fields

        resources_stack = list(resources_stack or [])
        node = page
        page_resources = node.Resources
        if page_resources:
            resources_stack.append(page_resources)

        for node in _ancestors(node):
            parent_resources = node.Resources
            if parent_resources:
                resources_stack.append(parent_resources)

        raw_fields = {}
        font_references = {}
        xobject_references = {}
        invalid_resources = {}

        while resources_stack:
            resource_dictionary = resources_stack.pop()
            for entry, raw_value in _raw_items(resource_dictionary):
                if entry not in selected or not raw_value:
                    continue

                value = _build_resource_value(resource_dictionary, raw_value)
                if isinstance(value, Dictionary):
                    invalid_resources.pop(entry, None)
                    target = raw_fields.setdefault(entry, {})
                    for key, item in _raw_items(value):
                        target[key] = item
                        if entry == 'Font':
                            _track_reference(font_references, value, key)
                        elif entry == 'XObject':
                            _track_reference(xobject_references, value, key)
                elif isinstance(value, Array):
                    if entry != 'ProcSet':
                        error = ResourceException(
                            "PDF resource {!r} must be a dictionary.".format(entry),
                            resource=str(entry),
                            recovery_action="repair the page resource dictionary or use another PDF",
                        )
                        if tolerate_invalid:
                            raw_fields.pop(entry, None)
                            invalid_resources[entry] = error
                            continue
                        raise error
                    invalid_resources.pop(entry, None)
                    if entry not in raw_fields:
                        raw_fields[entry] = set()
                    try:
                        for pname in value:
                            if isinstance(pname, Name):
                                raw_fields[entry].add(pname)
                            else:
                                raw_fields[entry].update(pname)
                    except (AttributeError, IndexError, KeyError, TypeError, ValueError) as cause:
                        error = ResourceException(
                            "PDF resource {!r} has invalid array values.".format(entry),
                            resource=str(entry),
                            recovery_action="repair the page resource dictionary or use another PDF",
                        )
                        if tolerate_invalid:
                            raw_fields.pop(entry, None)
                            invalid_resources[entry] = error
                            continue
                        raise error from cause
                else:
                    if tolerate_invalid:
                        invalid_resources[entry] = ResourceException(
                            "PDF resource {!r} has an unsupported value.".format(entry),
                            resource=str(entry),
                            recovery_action="repair the page resource dictionary or use another PDF",
                        )
                        continue
                    raise ResourceException(
                        "PDF resource {!r} has an unsupported value.".format(entry),
                        resource=str(entry),
                        recovery_action="repair the page resource dictionary or use another PDF",
                    )

        kwargs = dict(
            (entry, _LazyResourceMap(getattr(page, "doc", None), values))
            for entry, values in raw_fields.items()
            if isinstance(values, dict)
        )
        kwargs.update(
            (entry, values)
            for entry, values in raw_fields.items()
            if isinstance(values, set)
        )
        kwargs["_font_references"] = font_references
        kwargs["_xobject_references"] = xobject_references
        kwargs["_invalid_resources"] = invalid_resources
        return cls(**kwargs)


def _ancestors(node):
    """Yield the /Parent chain of a page-tree node, nearest first.

    A cyclic chain raises :class:`ParserException` instead of looping forever.
    """
    seen = set()
    while node.Parent:
        reference = _raw_reference(node, 'Parent')
        key = (reference.num, reference.gen) if reference is not None else id(node)
        if key in seen:
            raise ParserException(
                "Cyclic page tree: a /Parent chain loops back on itself",
                recovery_action="repair the page tree /Parent entries or use another PDF",
            )
        seen.add(key)
        parent = node.Parent
        if not isinstance(parent, DictBasedObject):
            log.warning("Ignoring a /Parent that is not a dictionary: the page tree ends here")
            return
        node = parent
        yield node


def _raw_reference(dictionary, key):
    if isinstance(dictionary, DictBasedObject):
        value = dict.__getitem__(dictionary, key)
    else:
        value = dictionary.get(key)
    return value if isinstance(value, IndirectReference) else None


def _track_reference(references, dictionary, key):
    reference = _raw_reference(dictionary, key)
    if reference is None:
        references.pop(key, None)
    else:
        references[key] = reference


def _raw_items(dictionary):
    """Iterate a dictionary without resolving DictBasedObject values."""
    if isinstance(dictionary, DictBasedObject):
        return [
            (key, dict.__getitem__(dictionary, key))
            for key in dict.keys(dictionary)
        ]
    try:
        return list(dictionary.items())
    except (AttributeError, TypeError) as error:
        raise ResourceException(
            "Page resources must be a dictionary.",
            resource="dictionary",
            recovery_action="repair the page resource dictionary or use another PDF",
        ) from error


def _build_resource_value(resource_dictionary, value):
    document = getattr(resource_dictionary, "doc", None)
    if document is not None:
        return document.build(value, lazy=True)
    return value
