import logging
log = logging.getLogger(__name__)

from ..types.native import Dictionary, Array, IndirectReference, Name
from ..types.objects import DictBasedObject
from ..types.objects import Page
from ..exceptions import ResourceException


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
    def from_page(cls, page: Page, resources_stack=None):
        """ Creates Resources object from Page instance """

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


def _raw_reference(dictionary, key):
    if isinstance(dictionary, DictBasedObject):
        value = dict.__getitem__(dictionary, key)
    else:
        value = dictionary.get(key)
    return value if isinstance(value, IndirectReference) else None
