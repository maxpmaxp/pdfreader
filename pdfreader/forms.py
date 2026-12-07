"""Read-only extraction of AcroForm (interactive form) fields.

Everything here reports what the file stores. Nothing is filled, validated,
flattened or rendered. These are the interactive fields of the catalog
``/AcroForm`` dictionary, not the reusable content streams that are called
*Form XObjects*.
"""
import itertools
import logging
from collections import namedtuple
from decimal import Decimal

from .exceptions import ParserLimitError, PDFException
from .signatures import (
    _FieldScan, _is_dict, _iter_field_nodes, _name, _text,
)
from .types.native import HexString, IndirectReference

_log = logging.getLogger(__name__)

#: Most entries read from one ``/Opt`` or ``/V`` array.
_MAX_OPTIONS = 100000
#: Most page annotation entries indexed to find the page of a widget.
_MAX_ANNOTATION_ENTRIES = 1000000

#: ``/Ff`` bit positions (1 based, as in ISO 32000-1 tables 221 to 228) and the
#: field types (``/FT``) the flag has a meaning for; ``None`` means every type.
_FLAGS = (
    ("read_only", 1, None),
    ("required", 2, None),
    ("no_export", 3, None),
    ("multiline", 13, ("Tx",)),
    ("password", 14, ("Tx",)),
    ("no_toggle_to_off", 15, ("Btn",)),
    ("radio", 16, ("Btn",)),
    ("pushbutton", 17, ("Btn",)),
    ("combo", 18, ("Ch",)),
    ("edit", 19, ("Ch",)),
    ("sort", 20, ("Ch",)),
    ("file_select", 21, ("Tx",)),
    ("multi_select", 22, ("Ch",)),
    ("do_not_spell_check", 23, ("Tx", "Ch")),
    ("do_not_scroll", 24, ("Tx",)),
    ("comb", 25, ("Tx",)),
    ("rich_text", 26, ("Tx",)),
    ("radios_in_unison", 26, ("Btn",)),
    ("commit_on_selection_change", 27, ("Ch",)),
)


class FormOption(namedtuple("FormOption", ("value", "label"))):
    """One entry of a choice field's ``/Opt`` array.

    ``value`` is the export value and ``label`` the text shown to the user.
    They are equal when the file stores the option as a single string.
    """

    __slots__ = ()


class FormWidget(namedtuple(
        "FormWidget",
        ("page_number", "rect", "appearance_state", "on_state", "appearance_states"))):
    """One widget annotation of a field: where it is drawn and which state shows.

    ``page_number``
        One-based page number (as in :meth:`~pdfreader.document.PDFDocument.page`),
        or ``None`` when the page cannot be found.
    ``rect``
        ``(left, bottom, right, top)`` in default user space units, normalised
        so that ``left <= right`` and ``bottom <= top``, or ``None`` when
        ``/Rect`` is missing or is not four numbers.
    ``appearance_state``
        The ``/AS`` name (the state the widget currently shows), or ``None``.
    ``on_state``
        For a check box or radio button, the name of its "on" state: the first
        key other than ``Off`` of the normal (or else down) appearance
        dictionary ``/AP``. ``None`` when there is no such key.
    ``appearance_states``
        Every key of the normal appearance dictionary, in stored order.
    """

    __slots__ = ()


def _field_type_of(pdf_type, flags):
    if pdf_type == "Tx":
        return "text"
    if pdf_type == "Btn":
        if flags & (1 << 16):
            return "pushbutton"
        return "radio" if flags & (1 << 15) else "checkbox"
    if pdf_type == "Ch":
        return "combo" if flags & (1 << 17) else "list"
    if pdf_type == "Sig":
        return "signature"
    return "unknown"


def _flag_property(bit, types):
    mask = 1 << (bit - 1)

    def getter(self):
        if types is not None and self.pdf_type not in types:
            return False
        return bool(self.flags & mask)

    return property(getter)


class FormField(object):
    """One terminal interactive form field, as stored in the file.

    All values are reported as stored; nothing is validated. Instances are
    read-only; get them from :attr:`pdfreader.document.PDFDocument.form_fields`.

    .. attribute:: name

       Fully qualified name: the partial names (``/T``) from the top of the
       field tree down to this field, joined with ``.``. ``None`` when no
       field on the way has a name. A partial name can itself contain ``.``,
       so the name is not always unambiguous.

    .. attribute:: partial_name

       The field's own ``/T`` text, or ``None``.

    .. attribute:: field_type

       ``"text"``, ``"checkbox"``, ``"radio"``, ``"pushbutton"``, ``"combo"``,
       ``"list"``, ``"signature"`` or ``"unknown"`` (no or unrecognised
       ``/FT``). Button and choice kinds come from the ``/Ff`` flags.

    .. attribute:: pdf_type

       The inherited ``/FT`` name (``Tx``, ``Btn``, ``Ch``, ``Sig``), or
       ``None``.

    .. attribute:: value, default_value

       ``/V`` and ``/DV``, inherited from the field's ancestors when the field
       has none. Strings are decoded as text strings (PDFDocEncoding or
       UTF-16), names (check boxes, radio buttons) are returned as ``str``. A
       multiple selection of a list box is a tuple. ``None`` when missing or
       not a string, name or array (a signature field's ``/V`` is a signature
       dictionary and is not reported here; see
       :attr:`~pdfreader.document.PDFDocument.signatures`).

    .. attribute:: checked

       For a check box or radio button: ``True`` when the stored value is a
       name or text string other than ``Off``. When the field has no usable
       ``/V`` (missing, or not a string or name) the ``/AS`` of its widgets
       decides, so ``checked`` does not tell whether the file stored a valid
       name. ``None`` for other field types.

    .. attribute:: selected_values

       Tuple of the selected values of a combo or list box (empty when
       nothing is selected or the field is another type).

    .. attribute:: flags

       The inherited ``/Ff`` integer (0 when missing). Named helpers:
       ``read_only``, ``required``, ``no_export``, ``multiline``,
       ``password``, ``file_select``, ``do_not_spell_check``,
       ``do_not_scroll``, ``comb``, ``rich_text`` (text fields),
       ``no_toggle_to_off``, ``radio``, ``pushbutton``, ``radios_in_unison``
       (buttons), ``combo``, ``edit``, ``sort``, ``multi_select``,
       ``commit_on_selection_change`` (choices). Each is ``False`` for a
       field of another type, because the bit means something else there.

    .. attribute:: options

       Tuple of :class:`FormOption` from the inherited ``/Opt`` of a choice
       field (empty for other types).

    .. attribute:: max_length

       The inherited ``/MaxLen`` as an ``int``, or ``None``.

    .. attribute:: alternate_name, mapping_name

       ``/TU`` (the tooltip or user-facing name) and ``/TM`` (the name used
       when exporting data) as text, or ``None``.

    .. attribute:: default_appearance, quadding

       The inherited ``/DA`` string and ``/Q`` justification (0 left, 1
       centred, 2 right), or ``None``. When they are ``None`` the interactive
       form's own :attr:`AcroForm.default_appearance` and
       :attr:`AcroForm.quadding` apply.

    .. attribute:: export_values

       For a check box or radio button: the distinct "on" state names of its
       widgets, in order.

    .. attribute:: widgets

       Tuple of :class:`FormWidget`, one per widget annotation, in the order
       of the file. A field the file does not draw has none.
    """

    __slots__ = (
        "name", "partial_name", "field_type", "pdf_type", "value",
        "default_value", "checked", "selected_values", "flags", "options",
        "max_length", "alternate_name", "mapping_name", "default_appearance",
        "quadding", "export_values", "widgets",
    )

    def __init__(self, name=None, partial_name=None, field_type="unknown",
                 pdf_type=None, value=None, default_value=None, checked=None,
                 selected_values=(), flags=0, options=(), max_length=None,
                 alternate_name=None, mapping_name=None,
                 default_appearance=None, quadding=None, export_values=(),
                 widgets=()):
        values = (
            name, partial_name, field_type, pdf_type, value, default_value,
            checked, tuple(selected_values), flags, tuple(options), max_length,
            alternate_name, mapping_name, default_appearance, quadding,
            tuple(export_values), tuple(widgets),
        )
        for slot, item in zip(self.__slots__, values):
            object.__setattr__(self, slot, item)

    def __setattr__(self, name, value):
        raise AttributeError("FormField is read-only")

    def __delattr__(self, name):
        raise AttributeError("FormField is read-only")

    def _key(self):
        return tuple(getattr(self, slot) for slot in self.__slots__)

    def __eq__(self, other):
        if not isinstance(other, FormField):
            return NotImplemented
        return self._key() == other._key()

    def __ne__(self, other):
        result = self.__eq__(other)
        return result if result is NotImplemented else not result

    def __hash__(self):
        return hash(self._key())

    def __repr__(self):
        return "FormField(name={!r}, field_type={!r}, value={!r})".format(
            self.name, self.field_type, self.value)


for _flag_name, _bit, _types in _FLAGS:
    setattr(FormField, _flag_name, _flag_property(_bit, _types))
del _flag_name, _bit, _types


class AcroForm(object):
    """The interactive form of a document (the catalog ``/AcroForm``).

    .. attribute:: fields

       Tuple of :class:`FormField`, terminal fields only, in the order of the
       field tree (depth first).

    .. attribute:: need_appearances

       ``True`` when ``/NeedAppearances`` is ``true``: the producer asks
       viewers to rebuild the field appearances, so the text a viewer shows may
       differ from the stored values.

    .. attribute:: has_xfa

       ``True`` when the form has an ``/XFA`` entry. The XFA data is not read
       or interpreted, and the AcroForm values of such a document can be
       placeholders for what the XFA form shows.

    .. attribute:: signature_flags

       The ``/SigFlags`` integer (0 when missing): bit 1 says the document
       has signatures, bit 2 that it must be saved incrementally.

    .. attribute:: default_appearance, quadding

       The form's ``/DA`` string and ``/Q`` justification, or ``None``.

    .. attribute:: truncated

       ``True`` when the walk of the field tree hit a limit (nesting deeper
       than 64 levels or more than 100000 entries) and fields may be missing.
    """

    __slots__ = (
        "fields", "need_appearances", "has_xfa", "signature_flags",
        "default_appearance", "quadding", "truncated", "_by_name",
    )

    def __init__(self, fields=(), need_appearances=False, has_xfa=False,
                 signature_flags=0, default_appearance=None, quadding=None,
                 truncated=False):
        object.__setattr__(self, "fields", tuple(fields))
        object.__setattr__(self, "need_appearances", bool(need_appearances))
        object.__setattr__(self, "has_xfa", bool(has_xfa))
        object.__setattr__(self, "signature_flags", signature_flags)
        object.__setattr__(self, "default_appearance", default_appearance)
        object.__setattr__(self, "quadding", quadding)
        object.__setattr__(self, "truncated", bool(truncated))
        by_name = {}
        for field in self.fields:
            if field.name is not None:
                by_name.setdefault(field.name, field)
        object.__setattr__(self, "_by_name", by_name)

    def __setattr__(self, name, value):
        raise AttributeError("AcroForm is read-only")

    def __delattr__(self, name):
        raise AttributeError("AcroForm is read-only")

    def get(self, name, default=None):
        """ The first field with this fully qualified name, or ``default`` """
        return self._by_name.get(name, default)

    def fields_on_page(self, page_number):
        """ Tuple of the fields with a widget on the one-based ``page_number`` """
        return tuple(
            field for field in self.fields
            if any(widget.page_number == page_number for widget in field.widgets)
        )

    def __iter__(self):
        return iter(self.fields)

    def __len__(self):
        return len(self.fields)

    def __repr__(self):
        return "AcroForm(fields={}, need_appearances={!r}, has_xfa={!r})".format(
            len(self.fields), self.need_appearances, self.has_xfa)


# -- helpers -----------------------------------------------------------------

def _int(value):
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _flags(value):
    value = _int(value)
    return value & 0xFFFFFFFF if value is not None else 0


def _items(value):
    """ At most ``_MAX_OPTIONS`` resolved items of an array object """
    return list(itertools.islice(value, _MAX_OPTIONS))


def _value(value):
    """ Python value of a /V or /DV entry: str, tuple of str or None """
    if isinstance(value, (bytes, HexString)):
        return _text(value)
    if isinstance(value, str):
        return str(value)
    if isinstance(value, list):
        # a selection never nests: nested arrays (possibly cyclic) are ignored
        items = [
            _text(item) if isinstance(item, (bytes, HexString)) else
            str(item) if isinstance(item, str) else None
            for item in _items(value)]
        return tuple(item for item in items if item is not None)
    return None


def _number(value):
    return value if isinstance(value, (int, float, Decimal)) and not isinstance(value, bool) else None


def _rect(value):
    if not isinstance(value, list):
        return None
    numbers = [_number(item) for item in _items(value)]
    if len(numbers) != 4 or any(item is None for item in numbers):
        return None
    try:
        left, bottom, right, top = (float(item) for item in numbers)
    except OverflowError:
        return None
    return min(left, right), min(bottom, top), max(left, right), max(bottom, top)


def _options(value):
    if not isinstance(value, list):
        return ()
    result = []
    for item in _items(value):
        if isinstance(item, (bytes, HexString)):
            text = _text(item)
            result.append(FormOption(text, text))
        elif isinstance(item, list):
            pair = _items(item)
            if len(pair) >= 2:
                export, label = _text(pair[0]), _text(pair[1])
                if export is None:
                    export = label
                if label is None:
                    label = export
                if export is not None:
                    result.append(FormOption(export, label))
    return tuple(result)


def _keys(value):
    """ The name keys of a dictionary (a stream or another type has none) """
    if not _is_dict(value):
        return ()
    return tuple(key for key in dict.keys(value) if isinstance(key, str))


def _states(widget):
    """ (on state, every normal appearance state) of a widget dictionary """
    appearance = widget.get("AP")
    if not _is_dict(appearance):
        return None, ()
    normal = _keys(appearance.get("N"))
    for key in normal + _keys(appearance.get("D")):
        if key != "Off":
            return key, normal
    return None, normal


class _PageLookup(object):
    """ Finds the page of a widget: by ``/P``, else by the pages' ``/Annots`` """

    def __init__(self, doc):
        self._doc = doc
        self._pages = None
        self._annotations = None
        self._shared = {}

    def shared(self, array, build):
        """ ``build(array)``, computed once per array object for one form read """
        key = (id(array), build.__name__)
        entry = self._shared.get(key)
        if entry is None:
            entry = self._shared[key] = (array, build(array))
        return entry[1]

    def _page_numbers(self):
        if self._pages is None:
            try:
                for _ in self._doc.pages():
                    pass
            except ParserLimitError:
                raise
            except PDFException:
                _log.warning("The page tree is damaged; widgets on later pages get no page number",
                             exc_info=True)
            sources = self._doc._page_tree_index._page_sources
            self._pages = dict(
                ((source.num, source.gen), number)
                for number, source in enumerate(sources, 1)
                if isinstance(source, IndirectReference))
        return self._pages

    def _annotation_pages(self):
        if self._annotations is None:
            result = {}
            budget = _MAX_ANNOTATION_ENTRIES
            number = 0
            while budget > 0:
                number += 1
                try:
                    page = self._doc.page(number)
                except IndexError:
                    break
                except ParserLimitError:
                    raise
                except PDFException:
                    _log.warning("Cannot read page %d while looking for widgets", number,
                                 exc_info=True)
                    break
                try:
                    annotations = page.get("Annots") if _is_dict(page) else None
                except ParserLimitError:
                    raise
                except PDFException:
                    _log.warning("Cannot read the annotations of page %d", number, exc_info=True)
                    continue
                if not isinstance(annotations, list):
                    continue
                for raw in itertools.islice(list.__iter__(annotations), budget):
                    budget -= 1
                    if not isinstance(raw, IndirectReference):
                        # an item resolved earlier by the caller remembers its reference
                        raw = getattr(raw, "__dict__", {}).get("_array_source_reference")
                    if isinstance(raw, IndirectReference):
                        result.setdefault((raw.num, raw.gen), number)
            else:
                _log.warning("Page annotation index cut off after %d entries",
                             _MAX_ANNOTATION_ENTRIES)
            self._annotations = result
        return self._annotations

    def find(self, key, node):
        raw = dict.get(node, "P")
        if isinstance(raw, IndirectReference):
            number = self._page_numbers().get((raw.num, raw.gen))
            if number is not None:
                return number
        if isinstance(key, tuple):
            return self._annotation_pages().get(key)
        return None


def _widget(field, lookup):
    node = field.node
    on_state, states = _states(node)
    return FormWidget(
        page_number=lookup.find(field.key, node),
        rect=_rect(node.get("Rect")),
        appearance_state=_name(node.get("AS")),
        on_state=on_state,
        appearance_states=states,
    )


def _widgets_of(field, children, lookup):
    node = field.node
    kids = node.get("Kids")
    if isinstance(kids, list) and kids:
        return [_widget(kid, lookup) for kid in children.get(field, ())
                if "T" not in kid.node]
    if node.get("Subtype") == "Widget" or "Rect" in node:
        return [_widget(field, lookup)]
    return []


def _shared_value(lookup, raw, build):
    """ Arrays shared by many fields (an inherited /Opt) are decoded once """
    if isinstance(raw, list):
        return lookup.shared(raw, build)
    return build(raw)


def _build_field(field, children, lookup):
    node = field.node
    pdf_type = field.inherited_name("FT")
    flags = _flags(field.inherited("Ff"))
    field_type = _field_type_of(pdf_type, flags)
    value = _shared_value(lookup, field.inherited("V"), _value)
    default_value = _shared_value(lookup, field.inherited("DV"), _value)
    widgets = _widgets_of(field, children, lookup)

    checked = None
    export_values = ()
    if field_type in ("checkbox", "radio"):
        if isinstance(value, str):
            checked = value != "Off"
        elif value is None:
            checked = any(
                widget.appearance_state not in (None, "Off") for widget in widgets)
        else:
            checked = False
        seen = []
        known = set()
        for widget in widgets:
            if widget.on_state is not None and widget.on_state not in known:
                known.add(widget.on_state)
                seen.append(widget.on_state)
        export_values = tuple(seen)

    selected = ()
    options = ()
    if field_type in ("combo", "list"):
        if isinstance(value, str):
            selected = (value,)
        elif isinstance(value, tuple):
            selected = value
        options = _shared_value(lookup, field.inherited("Opt"), _options)

    quadding = _int(field.inherited("Q"))
    return FormField(
        name=field.name,
        partial_name=field.partial,
        field_type=field_type,
        pdf_type=pdf_type,
        value=value,
        default_value=default_value,
        checked=checked,
        selected_values=selected,
        flags=flags,
        options=options,
        max_length=_nonnegative(field.inherited("MaxLen")),
        alternate_name=_text(node.get("TU")),
        mapping_name=_text(node.get("TM")),
        default_appearance=_text(field.inherited("DA")),
        quadding=quadding,
        export_values=export_values,
        widgets=widgets,
    )


def _nonnegative(value):
    value = _int(value)
    return value if value is not None and value >= 0 else None


def _has_kids(field):
    kids = field.node.get("Kids")
    return isinstance(kids, list) and len(kids) > 0


def _terminal_fields(nodes, truncated):
    """ (terminal field nodes, children of every node) of the walked tree.

    After a cut-off, a node whose ``/Kids`` were not followed is not a field. """
    children = {}
    named_kids = set()
    for field in nodes:
        if field.parent is not None:
            children.setdefault(field.parent, []).append(field)
            if "T" in field.node:
                named_kids.add(field.parent)
    fields = [
        field for field in nodes
        if (field.parent is None or "T" in field.node) and field not in named_kids
        and not (truncated and field not in children and _has_kids(field))
    ]
    return fields, children


def _entry(dictionary, key):
    try:
        return dictionary.get(key)
    except ParserLimitError:
        raise
    except PDFException:
        _log.warning("Cannot read the /AcroForm entry /%s", key, exc_info=True)
        return None


def _find_form(doc):
    """ :class:`AcroForm` of ``doc``, or ``None`` when it has no interactive form """
    root = doc.root
    if not _is_dict(root):
        return None
    try:
        acro_form = root.get("AcroForm")
    except ParserLimitError:
        raise
    except PDFException:
        _log.warning("Cannot read the /AcroForm entry", exc_info=True)
        return None
    if not _is_dict(acro_form):
        return None
    scan = _FieldScan()
    fields = []
    raw_fields = _entry(acro_form, "Fields")
    if isinstance(raw_fields, list):
        nodes = list(_iter_field_nodes(doc, raw_fields, scan))
        terminal, children = _terminal_fields(nodes, scan.truncated)
        lookup = _PageLookup(doc)
        for node in terminal:
            try:
                fields.append(_build_field(node, children, lookup))
            except ParserLimitError:
                raise
            except PDFException:
                _log.warning("Cannot read form field %r", node.name, exc_info=True)
    return AcroForm(
        fields=fields,
        need_appearances=_entry(acro_form, "NeedAppearances") is True,
        has_xfa=dict.get(acro_form, "XFA") is not None,
        signature_flags=_flags(_entry(acro_form, "SigFlags")),
        default_appearance=_text(_entry(acro_form, "DA")),
        quadding=_int(_entry(acro_form, "Q")),
        truncated=scan.truncated,
    )
