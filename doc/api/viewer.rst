.. meta::
   :description: SimplePDFViewer API for extracting PDF text and images, diagnosing glyphs, custom font mappings, and bounded rendering caches.
   :og:title: Extract PDF page content with SimplePDFViewer
   :og:description: Render PDF pages, read content-stream text and images, inspect glyph diagnostics, and configure viewer caches.
   :og:site_name: pdfreader documentation
   :og:type: article

Extract PDF page content with SimplePDFViewer
=============================================

:class:`~pdfreader.viewer.SimplePDFViewer` uses a
:class:`~pdfreader.document.PDFDocument` to navigate pages and interprets each
page's content operators. After :meth:`~pdfreader.viewer.SimplePDFViewer.render`,
the viewer's :attr:`~pdfreader.viewer.SimplePDFViewer.canvas` contains the
extracted data for the current page. Navigation resets the canvas, so render
again after moving to another page.

Viewer
------

Constructor: ``SimplePDFViewer(fobj, password='', cache_limits=None, *,
index=None, use_mmap=False, collect_glyph_diagnostics=False,
glyph_resolver=None, unknown_glyph_policy='legacy',
unknown_glyph_replacement='\ufffd')``. The first four parameters and
``index`` and ``use_mmap`` are passed to :class:`~pdfreader.document.PDFDocument`
(``fobj`` may be a binary file object or a path). The viewer is a context
manager; ``close()`` closes the input it owns.

.. list-table::
   :header-rows: 1
   :widths: 30 70

   * - Parameter
     - Meaning
   * - ``collect_glyph_diagnostics``
     - Record unresolved glyph codes in ``glyph_diagnostics``
       (see below).
   * - ``glyph_resolver``
     - Callback that maps a :class:`~pdfreader.GlyphInfo` to a string.
   * - ``unknown_glyph_policy``
     - ``legacy`` (default), ``diagnose``, ``replace``, ``escape`` or ``raise``.
   * - ``unknown_glyph_replacement``
     - Text used by the ``replace`` policy.

.. autoclass:: pdfreader.viewer.SimplePDFViewer

   .. autoproperty:: current_page
   .. autoattribute:: current_page_number
      :annotation:
   .. autoattribute:: gss
      :annotation:
   .. autoattribute:: canvas
      :annotation:
   .. autoattribute:: resources
      :annotation:

   .. autoproperty:: metadata
   .. autoproperty:: glyph_diagnostics
   .. autoproperty:: cache_statistics
   .. automethod:: render
   .. automethod:: navigate
   .. automethod:: next
   .. automethod:: prev
   .. autoproperty:: annotations
   .. automethod:: __iter__
   .. automethod:: iter_pages
   .. automethod:: stream_pages
   .. autoproperty:: closed
   .. automethod:: clear_caches
   .. automethod:: close

Unknown glyph diagnostics
-------------------------

PDF text stores font-specific codes, not necessarily Unicode. A missing or
incomplete ``ToUnicode`` map can therefore make some extracted characters
unreliable. Enable structured diagnostics when you need to audit those codes::

  viewer = SimplePDFViewer(source, collect_glyph_diagnostics=True)
  viewer.render()
  for diagnostic in viewer.glyph_diagnostics:
      print(diagnostic.font_key, diagnostic.code_hex, diagnostic.count)

Collection is disabled by default and enabling it does not change
``canvas.strings`` or ``canvas.text_content``. Records are document-local and
deduplicated by stable font identity plus raw source-code bytes. Page numbers
and font resource names are retained as bounded context, including text drawn
inside Form XObjects. ``cid`` and ``gid`` remain ``None`` unless the PDF gives
pdfreader a reliable value; do not assume that the source code, CID, GID, or
Unicode code point are interchangeable.

For a task-oriented workflow that starts with an extraction symptom, see
:doc:`../text-extraction`.

.. autoclass:: pdfreader.GlyphInfo

   .. autoproperty:: code_hex

.. autoclass:: pdfreader.GlyphDiagnostic

   .. autoproperty:: code_hex

.. autoclass:: pdfreader.GlyphDiagnostics

   .. attribute:: max_entries

      Optional cap on distinct entries (``None``, the default, is unlimited).

   .. attribute:: overflow

      Number of occurrences dropped because ``max_entries`` was reached.

   .. automethod:: clear

Custom glyph resolution
-----------------------

When a PDF does not provide a reliable Unicode mapping, pass a document-local
resolver to map the structured source code yourself::

  def resolve_glyph(info):
      font_mappings = {
          "FontOne": {"02": "\u03b1"},
          "FontTwo": {"02": "\u03b2"},
      }
      return font_mappings.get(info.font_name, {}).get(info.code_hex)

  viewer = SimplePDFViewer(source, glyph_resolver=resolve_glyph)
  viewer.render()

The callback receives a :class:`~pdfreader.GlyphInfo` and returns a Unicode
string, including an empty string when the code should be omitted. Return
``None`` to leave the code to ``unknown_glyph_policy``. The callback runs only
when ``ActualText``, ``ToUnicode``, a standard encoding, or an encoding
``Differences`` entry cannot provide a reliable value. The same resolver and
policy state is shared by nested Form XObjects and decoder-cache entries, but
never by a different viewer or document.

``font_key`` distinguishes fonts within the current document. ``font_name`` is
useful display metadata, but it is not guaranteed to be unique. A single
numeric offset or global replacement table is unsafe: character codes are
font-specific, may contain one or more bytes, and are not interchangeable with
CIDs, GIDs, or Unicode code points. Key custom mappings by ``font_key`` plus
``raw_code`` (or ``code_hex``), and use ``cid`` or ``gid`` only when the record
provides one.

Unknown-glyph policies
~~~~~~~~~~~~~~~~~~~~~~

Select the fallback applied when the resolver returns ``None``:

``legacy``
  Preserve pdfreader's historical fallback. This is the default.

``diagnose``
  Preserve the legacy fallback while automatically collecting
  :attr:`~pdfreader.viewer.SimplePDFViewer.glyph_diagnostics`.

``replace``
  Emit ``unknown_glyph_replacement``, which defaults to the Unicode replacement
  character ``\ufffd``.

``escape``
  Emit every source byte as an ASCII escape. For example, the two-byte code
  ``8005`` becomes ``\\x80\\x05``.

``raise``
  Raise :class:`~pdfreader.UnknownGlyphError` with the unresolved
  :class:`~pdfreader.GlyphInfo` available as ``error.glyph``.

For example::

  viewer = SimplePDFViewer(
      source,
      unknown_glyph_policy="replace",
      unknown_glyph_replacement="[unknown]",
  )

All resolver and policy behavior is opt-in. With neither option, existing
extraction output remains unchanged. ``collect_glyph_diagnostics=True`` also
retains the exact legacy output; use the ``diagnose`` policy when custom glyph
handling should additionally honor reliable ``ActualText`` spans.

See :doc:`../text-extraction` for mapping guidance and examples of strict and
replacement-based extraction pipelines.

.. autoclass:: pdfreader.UnknownGlyphError

Page-at-a-time records
----------------------

:meth:`~pdfreader.viewer.SimplePDFViewer.stream_pages` returns a
:class:`~pdfreader.streaming.StreamingPageIterator`; see :doc:`../streaming`
for the categories, limits and examples.

.. autoclass:: pdfreader.streaming.StreamingPageIterator

   .. automethod:: close

.. autoclass:: pdfreader.streaming.StreamingPage

   .. automethod:: as_dict

.. autoclass:: pdfreader.streaming.ExtractionCategories
   :members: normalize

Canvas output
-------------

``strings`` contains decoded string fragments in content-stream order.
``grouped_strings`` preserves each text-showing operation as one group.
``text_content`` preserves decoded text alongside PDF content operators. None
of these values reconstructs visual paragraphs, columns, or tables.

.. autoclass:: pdfreader.viewer.SimpleCanvas

   .. autoattribute:: text_content
      :annotation:
   .. autoattribute:: strings
      :annotation:
   .. autoattribute:: grouped_strings
      :annotation:
   .. autoattribute:: annotations
      :annotation:
   .. autoattribute:: images
      :annotation:
   .. autoattribute:: inline_images
      :annotation:
   .. autoattribute:: forms
      :annotation:
   .. automethod:: copy

Graphics state and resources
----------------------------

.. autoclass:: pdfreader.viewer.GraphicsState

   .. autoattribute:: CTM
      :annotation:
   .. autoattribute:: LW
      :annotation:
   .. autoattribute:: LC
      :annotation:
   .. autoattribute:: LJ
      :annotation:
   .. autoattribute:: ML
      :annotation:
   .. autoattribute:: D
      :annotation:
   .. autoattribute:: RI
      :annotation:
   .. autoattribute:: I
      :annotation:
   .. autoattribute:: Font
      :annotation: [font_name, font_size]
   .. autoattribute:: Tc
      :annotation:
   .. autoattribute:: Tw
      :annotation:
   .. autoattribute:: Tz
      :annotation:
   .. autoattribute:: TL
      :annotation:
   .. autoattribute:: Tr
      :annotation:
   .. autoattribute:: Ts
      :annotation:

.. autoclass:: pdfreader.viewer.GraphicsStateStack

   .. autoproperty:: state
   .. automethod:: save_state
   .. automethod:: restore_state

.. autoclass:: pdfreader.viewer.Resources

.. autoclass:: pdfreader.viewer.PageDoesNotExist
