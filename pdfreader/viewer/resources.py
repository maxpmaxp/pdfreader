import logging
log = logging.getLogger(__name__)

from ..types.native import Dictionary, Array, IndirectReference, Name
from ..types.objects import DictBasedObject
from ..types.objects import Page
from ..exceptions import ResourceException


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


class Resources(object):
    """ Page resources.
        See `sec 7.8.3 Resource Dictionaries <https://opensource.adobe.com/dc-acrobat-sdk-docs/standards/pdfstandards/pdf/PDF32000_2008.pdf#page=82>`_ """
    _fields = ('ExtGState', 'ColorSpace', 'Pattern', 'Shading', 'XObject', 'Font', 'ProcSet', 'Properties')

    def __init__(self, **kwargs):
        self._font_references = kwargs.pop('_font_references', {})
        self.ExtGState = kwargs.get('ExtGState') or {}
        self.ColorSpace = kwargs.get('ColorSpace') or {}
        self.Pattern = kwargs.get('Pattern') or {}
        self.Shading = kwargs.get('Shading') or {}
        self.XObject = kwargs.get('XObject') or {}
        self.Font = kwargs.get('Font') or {}
        self.ProcSet = kwargs.get('ProcSet') or set() # supposed to be a set predefined procedures names
        self.Properties = kwargs.get('Properties') or {}

    def font_reference(self, name):
        """Return the original indirect reference for a font, if available."""
        return self._font_references.get(name)

    @classmethod
    def from_page(cls, page: Page, resources_stack=None, intent=None):
        """ Creates Resources object from Page instance """

        if intent is not None and not intent.full:
            return cls._from_page_selective(page, resources_stack, intent)

        resources_stack = resources_stack or []
        # get current page resources
        node = page
        if node.Resources:
            resources_stack.append(node.Resources)

        # get parent pages tree nodes (Pages objects)
        while node.Parent:
            node = node.Parent
            if node.Resources:
                resources_stack.append(node.Resources)

        # build resources inheriting from parents if missing
        kwargs = {}
        font_references = {}
        while resources_stack:
            res = resources_stack.pop()
            try:
                entries = res.items()
            except AttributeError as error:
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
                            reference = _raw_reference(dict_or_array, k)
                            if reference is None:
                                font_references.pop(k, None)
                            else:
                                font_references[k] = reference
                elif isinstance(dict_or_array, Array):
                    if entry not in kwargs:
                        kwargs[entry] = set()
                    try:
                        for pname in dict_or_array:
                            if isinstance(pname, Name):
                                kwargs[entry].add(pname)
                            else:
                                kwargs[entry].update(pname)
                    except (AttributeError, TypeError, ValueError) as error:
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
        return Resources(**kwargs)

    @classmethod
    def _from_page_selective(cls, page, resources_stack, intent):
        if not intent.resource_fields:
            return cls()

        resources_stack = list(resources_stack or [])
        node = page
        page_resources = node.Resources
        if page_resources:
            resources_stack.append(page_resources)

        while node.Parent:
            node = node.Parent
            parent_resources = node.Resources
            if parent_resources:
                resources_stack.append(parent_resources)

        selected = intent.resource_fields
        raw_fields = {}
        font_references = {}

        while resources_stack:
            resource_dictionary = resources_stack.pop()
            for entry, raw_value in _raw_items(resource_dictionary):
                if entry not in selected or not raw_value:
                    continue

                value = _build_resource_value(resource_dictionary, raw_value)
                if isinstance(value, Dictionary):
                    target = raw_fields.setdefault(entry, {})
                    for key, item in _raw_items(value):
                        target[key] = item
                        if entry == 'Font':
                            reference = _raw_reference(value, key)
                            if reference is None:
                                font_references.pop(key, None)
                            else:
                                font_references[key] = reference
                elif isinstance(value, Array):
                    if entry not in raw_fields:
                        raw_fields[entry] = set()
                    try:
                        for pname in value:
                            if isinstance(pname, Name):
                                raw_fields[entry].add(pname)
                            else:
                                raw_fields[entry].update(pname)
                    except (AttributeError, TypeError, ValueError) as error:
                        raise ResourceException(
                            "PDF resource {!r} has invalid array values.".format(entry),
                            resource=str(entry),
                            recovery_action="repair the page resource dictionary or use another PDF",
                        ) from error
                else:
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
        if "ProcSet" in raw_fields:
            kwargs["ProcSet"] = raw_fields["ProcSet"]
        kwargs["_font_references"] = font_references
        return cls(**kwargs)


def _raw_reference(dictionary, key):
    if isinstance(dictionary, DictBasedObject):
        value = dict.__getitem__(dictionary, key)
    else:
        value = dictionary.get(key)
    return value if isinstance(value, IndirectReference) else None


def _raw_items(dictionary):
    """Iterate a dictionary without resolving DictBasedObject values."""
    if isinstance(dictionary, DictBasedObject):
        return [
            (key, dict.__getitem__(dictionary, key))
            for key in dict.keys(dictionary)
        ]
    try:
        return list(dictionary.items())
    except AttributeError as error:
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
