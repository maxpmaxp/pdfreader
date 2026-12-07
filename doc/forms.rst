.. meta::
   :description: Read interactive AcroForm fields from a PDF in Python with pdfreader: names, types, values, options, flags and widget positions. Read-only.
   :og:title: Read PDF form fields with pdfreader
   :og:description: List the interactive form fields of a PDF with their qualified names, types, values, choice options, flags and the pages and rectangles of their widgets. Read-only.
   :og:site_name: pdfreader documentation
   :og:type: article

Read PDF form fields with pdfreader
===================================

Read this page to list the interactive form fields of a PDF (text boxes, check
boxes, radio buttons, drop-down lists, signature fields...) and the values
stored in them.
:attr:`~pdfreader.document.PDFDocument.form_fields` returns one read-only
:class:`~pdfreader.forms.FormField` per field, and
:attr:`~pdfreader.document.PDFDocument.form` returns the form as a whole.

.. note::

   These are **AcroForm** fields: the ``/AcroForm`` entry of the document
   catalog and the widget annotations that draw its fields. They are not
   *form XObjects*, the reusable pieces of page content that
   ``canvas.forms`` holds (see :doc:`examples/extract_form_text`). A PDF has at
   most one interactive form, so the field list belongs to the document, not to
   a page; a field can have widgets on several pages, and each widget knows
   its page.

pdfreader reads what the file stores. It does not fill, flatten, validate,
calculate or render a form, and it does not write one.

List the fields
---------------

Keep the binary file open while the document is in use. The bundled
``allotment-plot-request.pdf`` is a fictional two-page form with one field of
each kind:

.. doctest::

  >>> with open(os.path.join(samples_dir, 'allotment-plot-request.pdf'), 'rb') as stream:
  ...     document = PDFDocument(stream)
  ...     for field in document.form_fields:
  ...         print(field.name, '|', field.field_type, '|', repr(field.value))
  applicant.name | text | 'Ada Quillfeather'
  applicant.email | text | 'ada@example.org'
  applicant.city | text | 'Zürich'
  newsletter | checkbox | 'Yes'
  plot_size | radio | 'Medium'
  area | combo | 'north'
  member_code | text | '123456'
  comments | text | 'First line\rSecond line'
  send | pushbutton | None
  crops | list | ('beans', 'kale')
  member_signature | signature | None

The list is built again on every access, in the order of the field tree (depth
first). Only terminal fields are listed: ``applicant`` in the example is a
parent that groups ``name``, ``email`` and ``city`` and has no value of its
own. ``document.form_fields`` is ``[]`` when the document has no interactive
form, and :class:`~pdfreader.exceptions.NavigationException` is raised once the
document is closed.

The form as a whole
-------------------

:attr:`~pdfreader.document.PDFDocument.form` returns an
:class:`~pdfreader.forms.AcroForm`, or ``None`` when the catalog has no
``/AcroForm`` dictionary:

.. doctest::

  >>> with open(os.path.join(samples_dir, 'allotment-plot-request.pdf'), 'rb') as stream:
  ...     form = PDFDocument(stream).form
  >>> len(form), form.need_appearances, form.has_xfa
  (11, True, False)
  >>> form.get('applicant.email').default_value
  'member@example.org'
  >>> [field.name for field in form.fields_on_page(2)]
  ['send', 'crops', 'member_signature']

``fields``
  The tuple that ``form_fields`` returns as a list. ``get(name)`` finds a
  field by its qualified name (the first one when a name is repeated) and
  ``fields_on_page(number)`` the fields that have a widget on a one-based page.

``need_appearances``
  ``/NeedAppearances`` is ``true``: the producer asks viewers to regenerate
  the appearance of the fields, so what a viewer displays may differ from the
  stored values. pdfreader reports the stored values.

``has_xfa``
  The form has an ``/XFA`` entry. XFA (XML Forms Architecture) is a separate,
  XML-based form technology; pdfreader does **not** read or interpret it. For
  such a document the AcroForm fields can be placeholders for what the XFA form
  shows, so ``has_xfa`` is a warning that the values here may not be the whole
  story.

``signature_flags``, ``default_appearance``, ``quadding``
  The form's ``/SigFlags``, ``/DA`` and ``/Q``. A field with no ``default_appearance``
  or ``quadding`` of its own uses these.

``truncated``
  The field tree was cut off by a limit (see below) and fields may be missing.

What a FormField holds
----------------------

``name``, ``partial_name``
  The fully qualified name is the partial names (``/T``) from the top of the
  field tree down to the field, joined with ``.``; ``partial_name`` is the
  field's own. A partial name may itself contain a dot, so ``a.b`` can name a
  field ``b`` inside ``a`` or a field called ``a.b``. ``None`` when no field on
  the way has a name.

``field_type``, ``pdf_type``
  ``field_type`` is one of ``text``, ``checkbox``, ``radio``, ``pushbutton``,
  ``combo``, ``list``, ``signature`` or ``unknown``. ``pdf_type`` is the
  inherited ``/FT`` name (``Tx``, ``Btn``, ``Ch``, ``Sig``). The kinds of
  buttons and choices come from the ``/Ff`` flags. A field with a missing or
  unrecognised ``/FT`` is ``unknown``.

``value``, ``default_value``
  ``/V`` and ``/DV`` as Python values. Text is decoded like :doc:`metadata`
  strings (PDFDocEncoding, UTF-16 and UTF-8 with a byte order mark), a name such
  as a check box state is a ``str`` (``'Yes'``, ``'Off'``) and a multiple
  selection is a tuple of ``str``. ``None`` when missing or of another type;
  the value of a signature field is a signature dictionary and is reported by
  :attr:`~pdfreader.document.PDFDocument.signatures` instead. A value stored as
  a stream (rich text) is not read.

``checked``, ``export_values``
  For check boxes and radio buttons. ``checked`` is ``True`` when the stored
  value is a name other than ``Off`` (without a value, the ``/AS`` state of
  the widgets decides), ``None`` for other types. ``export_values`` are the
  "on" state names found in the widgets' appearance dictionaries: one for a
  check box, one per button for a radio group (their names, such as
  ``Small``, ``Medium``, ``Large`` in the sample, are what ``value`` is
  compared with).

``selected_values``, ``options``
  For combo and list boxes: the selection as a tuple (a single value is a
  one-item tuple) and the ``/Opt`` entries as :class:`~pdfreader.forms.FormOption`
  ``(value, label)`` pairs. An option stored as one string has the same value
  and label. A single-entry or malformed pair is skipped.

``flags`` and the flag helpers
  ``flags`` is the inherited ``/Ff`` integer. ``read_only``, ``required`` and
  ``no_export`` apply to every type. ``multiline``, ``password``,
  ``file_select``, ``do_not_scroll``, ``comb`` and ``rich_text`` are for text
  fields, ``no_toggle_to_off``, ``radio``, ``pushbutton`` and
  ``radios_in_unison`` for buttons, ``combo``, ``edit``, ``sort``,
  ``multi_select`` and ``commit_on_selection_change`` for choices, and
  ``do_not_spell_check`` for text and choices. A helper is ``False`` for a field
  of another type because the same bit means something else there.

``max_length``, ``alternate_name``, ``mapping_name``
  ``/MaxLen`` (inherited), ``/TU`` (the tooltip or user-facing name) and ``/TM``
  (the name to use when exporting the data). ``/TU`` and ``/TM`` are not
  inherited.

``default_appearance``, ``quadding``
  The inherited ``/DA`` string and ``/Q`` alignment (0 left, 1 centred, 2
  right). Not interpreted.

``widgets``
  A tuple of :class:`~pdfreader.forms.FormWidget`, one for each widget
  annotation of the field, in file order:

  ``page_number``
    One-based, like :meth:`~pdfreader.document.PDFDocument.page`. It comes from
    the widget's ``/P`` entry when that names a page of the document, and
    otherwise from the page whose ``/Annots`` array lists the widget; ``None``
    when neither finds it.
  ``rect``
    ``(left, bottom, right, top)`` from ``/Rect``, normalised so that
    ``left <= right`` and ``bottom <= top``, or ``None``.
  ``appearance_state``
    The ``/AS`` name (the state the widget shows), or ``None``.
  ``on_state``, ``appearance_states``
    The "on" state name of a check box or radio button and all the keys of the
    widget's normal appearance dictionary.

.. doctest::

  >>> radio = form.get('plot_size')
  >>> radio.export_values, radio.value, radio.checked
  (('Small', 'Medium', 'Large'), 'Medium', True)
  >>> [(w.on_state, w.appearance_state) for w in radio.widgets]
  [('Small', 'Off'), ('Medium', 'Medium'), ('Large', 'Off')]
  >>> form.get('area').options[1]
  FormOption(value='south', label='South field')
  >>> form.get('member_code').comb, form.get('member_code').max_length
  (True, 6)

Inheritance and widgets
-----------------------

``/FT``, ``/Ff``, ``/V``, ``/DV``, ``/Opt``, ``/MaxLen``, ``/DA`` and ``/Q``
are inherited: when a field does not have the entry, the nearest ancestor that
has it supplies it. The ancestors are the nodes above the field in the
``/Fields``/``/Kids`` tree, so the result does not depend on ``/Parent``
entries. The radio group of the sample states ``/FT``, the flags and the
value once and its three buttons inherit them.

A field dictionary can be its own widget annotation (a *merged* field and
widget, like most fields of the sample), or can have ``/Kids`` that are widget
annotations without a partial name (like the radio buttons). A kid with a
``/T`` is a child field, not a widget. Widgets are reported in the order of
the file; a widget listed under two fields is reported for the first.
Annotations that are on a page but not reachable from ``/AcroForm /Fields`` are
not part of the form and are not listed.

Encrypted and damaged files
---------------------------

Strings are decrypted with the document password like any other string
(:ref:`compat-encryption`). Reading follows the conventions for damaged files
(:doc:`malformed-pdfs`): the same bounded, cycle-safe walk as for signatures
(at most 64 levels and 100000 entries, each object visited once), wrongly typed
entries give ``None``, an empty tuple or ``False`` instead of an exception, and
a field object that cannot be read is skipped with a logged warning.
``form.truncated`` tells you when a limit cut the walk short.

To find the pages of widgets the first access walks the page tree once; a
document whose page tree is damaged still lists its fields, with
``page_number`` ``None`` for the widgets that could not be placed.

Read-only boundary
------------------

pdfreader does not fill, flatten, validate, calculate or sign forms, does not run
the JavaScript actions or the calculation order of a form, does not render
appearance streams and does not interpret XFA. For the signature that a
signature field may hold, see :doc:`signatures`. For the object model see
:doc:`api/document`; for a comparison with other libraries see
:doc:`comparison`.
