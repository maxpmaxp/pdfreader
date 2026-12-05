.. meta::
   :description: Diagnose missing or incorrect PDF text in Python with pdfreader glyph diagnostics, custom font mappings, and unknown-glyph policies.
   :google-site-verification: JxOmE0CjwDilnJCbNX5DOrH78HKS6snrAxA1SGvyAzs
   :og:title: Diagnose and customize PDF text extraction with pdfreader
   :og:description: Inspect unresolved PDF font codes, add document-local Unicode mappings, and choose safe fallback behavior.
   :og:site_name: pdfreader documentation
   :og:type: article

Diagnose and customize PDF text extraction
===========================================

PDF files usually store text as font-specific character codes. A code such as
``02`` does not inherently mean a Unicode character: its meaning depends on
the active font and the mappings embedded in that PDF. When a document omits
or corrupts those mappings, extracted text can contain unexpected characters
even though the page looks correct in a visual PDF reader.

pdfreader decodes text with the font's ``ToUnicode`` map, its ``/Encoding``
(including ``Differences``), or the default encoding of a non-embedded
standard Latin font. Its opt-in glyph tools cover the remaining unresolved
codes without changing the default extraction behavior. ``ActualText`` is
honored only when you opt in with a ``glyph_resolver`` or an
``unknown_glyph_policy`` other than ``legacy`` (see below). None of this
reconstructs visual layout or performs OCR.

A ``ToUnicode`` destination is read as UTF-16BE, so a surrogate pair is one
character (``<D83DDE00>`` is U+1F600) and several code units are several
characters (``<00660069>`` is ``fi``). For a ``bfrange`` the last code unit
increases along the range. A surrogate that is not part of a pair cannot be
represented in text and is extracted as U+FFFD, in ``ToUnicode`` maps and in
glyph names such as ``uniD83D``.

If a page is a scan with no usable text layer, inspect the page images and use
an OCR workflow outside pdfreader. See :doc:`images` for the image boundary.

Confirm the text-extraction boundary
------------------------------------

:attr:`~pdfreader.viewer.SimpleCanvas.strings` contains decoded fragments in
PDF content-stream order: the order the producing application wrote it, which
can differ from the visual order. There are no text positions, line breaks, or
reading-order guarantees on the canvas. Layout-aware extraction is not
implemented yet; see `issue #187
<https://github.com/maxpmaxp/pdfreader/issues/187>`_. As a workaround,
``canvas.text_content`` keeps the positioning operators (``Td``, ``Tm``,
``TL``) next to the decoded strings, so you can track the text matrix
yourself. Before adding a custom mapping, check whether the
problem is an unresolved character code or a layout-reconstruction task. See
:doc:`examples/extract_page_text` for the available text representations.

Collect unknown-glyph diagnostics
---------------------------------

Enable diagnostics when you need to identify the font and raw source bytes
behind unresolved text::

  from pdfreader import SimplePDFViewer

  with open("document.pdf", "rb") as stream:
      viewer = SimplePDFViewer(stream, collect_glyph_diagnostics=True)
      for canvas in viewer:
          process(canvas.strings)

      for diagnostic in viewer.glyph_diagnostics:
          print(
              diagnostic.font_key,
              diagnostic.code_hex,
              diagnostic.count,
              diagnostic.page_numbers,
          )

Diagnostics are disabled by default. Enabling them preserves the historical
``strings`` and ``text_content`` output. Repeated occurrences are aggregated,
and page numbers and font resource names provide bounded context. Use
``viewer.glyph_diagnostics.clear()`` to discard collected records without
disabling collection.

Diagnostics limits:

* Entries are deduplicated by font, raw code, ``cid`` and ``gid``. Repeats
  increment ``count``.
* Each entry keeps at most 16 distinct page numbers and 16 distinct resource
  names; ``contexts_truncated`` becomes ``True`` when more were seen.
* By default there is no cap on the number of distinct entries, so a document
  with many fonts and unmapped codes grows the collection. Call ``clear()``
  between pages if that matters, or use :doc:`streaming` with the
  ``diagnostics`` category, which clears per page. To bound memory, set
  ``viewer.glyph_diagnostics.max_entries = 1000`` before rendering. Once ``max_entries`` distinct entries exist,
  occurrences of codes that are not yet recorded are counted in ``glyph_diagnostics.overflow`` (reset by
  ``clear()``) instead of being stored; recorded entries keep counting.
* A code is recorded before the resolver runs, so codes your resolver maps
  still appear in the diagnostics.
* The collection is a plain ordered dictionary with no locking. It is not
  thread-safe: use one viewer (and one diagnostics object) per thread.

Each record also carries ``font_name``, ``font_subtype``, ``font_encoding``,
``resource_names`` and ``page_numbers`` (see :class:`~pdfreader.GlyphInfo` and
:class:`~pdfreader.GlyphDiagnostic`). ``font_key`` is a stable identity within the current document. ``font_name``
is display metadata and may be missing or duplicated. ``raw_code`` contains
the original bytes; ``code_hex`` is the same value formatted as uppercase
hexadecimal. ``cid`` and ``gid`` are populated only when the PDF provides a
reliable value.

Add a document-local glyph resolver
-----------------------------------

After confirming the intended text independently, pass a callback that maps
an unresolved :class:`~pdfreader.GlyphInfo` to a Unicode string::

  def resolve_glyph(info):
      replacements = {
          ("object:17:0", "02"): "α",
          ("object:17:0", "03"): "β",
      }
      return replacements.get((info.font_key, info.code_hex))

  from pdfreader import SimplePDFViewer

  with open("document.pdf", "rb") as stream:
      viewer = SimplePDFViewer(stream, glyph_resolver=resolve_glyph)
      viewer.render()
      text = "".join(viewer.canvas.strings)

Passing ``glyph_resolver``, or any ``unknown_glyph_policy`` other than
``legacy``, also switches on ``ActualText`` handling: text inside
a ``/Span <</ActualText (...)>> BDC ... EMC`` block is replaced by the
``ActualText`` string (once per block; later strings in the block decode to
``""``). With the default ``legacy`` policy and no resolver, ``ActualText`` is
ignored and the font codes are decoded as usual.

Return a string to replace the unresolved code, an empty string to omit it, or
``None`` to continue to the configured fallback policy. A resolver is scoped
to one viewer and is also used by nested Form XObjects rendered through that
viewer. It never becomes a process-global font mapping.

Key mappings by ``font_key`` and ``raw_code`` or ``code_hex``. Do not apply a
numeric offset or one global character table: PDF character codes can be
multi-byte and are not interchangeable with CIDs, glyph IDs, or Unicode code
points.

Choose an unknown-glyph policy
------------------------------

``unknown_glyph_policy`` controls codes that reliable PDF mappings and the
custom resolver do not handle. The accepted values are exactly ``legacy``,
``diagnose``, ``replace``, ``escape``, and ``raise``; any other value (for
example ``"warn"`` or ``"strict"``) raises ``ValueError``.

``legacy``
  Preserve pdfreader's historical fallback. This is the default. A code that
  the font's ``ToUnicode`` map does not cover is consumed whole when its width
  is known (the single code width of the map, or the declared codespace
  ranges), so the codes after it stay aligned. Without that information the
  string is read one byte at a time, as before. It is read as a Latin-1
  character when it is a zero byte followed by a printable byte (``0041``
  gives ``A``), and dropped when it has no such reading (``0001`` is a glyph
  index, not a control character, and ``8041`` is not text).

``diagnose``
  Preserve the legacy fallback and collect structured diagnostics (it enables
  collection, like ``collect_glyph_diagnostics=True``).

``replace``
  Emit ``unknown_glyph_replacement``. The default replacement is ``�``.

``escape``
  Emit every raw byte as an ASCII escape. For example, ``8005`` becomes
  ``\x80\x05``.

``raise``
  Raise :class:`~pdfreader.UnknownGlyphError`. Inspect ``error.glyph`` for the
  structured font and source-code information.

The policy and the resolver apply to each unresolved code individually. In a
string that mixes codes, the codes that a ``ToUnicode`` map or an encoding
resolves keep their text and only the unresolved ones are replaced or escaped.
The exception is a font that has no reliable mapping at all (a simple font
without ``/Encoding`` or ``ToUnicode`` whose base encoding the PDF
specification does not define, or a CID font whose CMap only maps codes to
CIDs): every code of such a font is unresolved, because pdfreader's historical
Latin-1 guess is not a reliable mapping, so ``replace`` and ``escape`` apply to
the whole string. Use ``glyph_resolver`` to supply the mapping for those fonts.

The standard Symbol and ZapfDingbats fonts are in this group: without
``ToUnicode`` or ``/Encoding`` their codes are decoded with the Latin-1 guess
(a Symbol ``a`` comes out as ``a``, not alpha), and ``diagnose`` reports every
code. Non-embedded standard Latin fonts (Helvetica, Times, Courier and their
variants) and non-symbolic TrueType fonts without ``/Encoding`` have a defined
default encoding, so their codes are never reported as unknown.

There is deliberately no ``warn`` policy. A warning has no useful default
destination in a library, and a once-per-code warning needs the same
per-document state as the diagnostics: use ``diagnose`` and read
``viewer.glyph_diagnostics`` (or log from a ``glyph_resolver`` that returns
``None``).

The resolver is called once per occurrence and its results are not cached,
because resolvers may be stateful. The per-occurrence overhead is small (on
the order of microseconds); if your resolver is expensive, memoize it
yourself, for example with :func:`functools.lru_cache` keyed by
``(info.font_key, info.code_hex)``.

Precedence for one unresolved code, in order:

1. Reliable PDF mappings (``ActualText``, ``ToUnicode``, encodings).
2. ``glyph_resolver``, if given. A string (including ``""``) is used as is and
   the policy is not consulted. ``None`` falls through to the policy.
3. ``unknown_glyph_policy``.

A resolver that returns a non-string, non-``None`` value raises ``TypeError``.
Any exception raised inside the resolver propagates to the caller unchanged;
pdfreader does not catch it.

The example PDF ``lantern-lane-menu-fonts.pdf`` has one unmapped code, byte ``67`` (the lantern
ornament), in the text after ``(555) 010-0142``. The helper below shows what each setting emits at
that position:

.. testsetup::

   import os.path
   from pdfreader import SimplePDFViewer, UnknownGlyphError
   sample = os.path.join(samples_dir, "lantern-lane-menu-fonts.pdf")

   def around(**options):
       with open(sample, "rb") as stream:
           viewer = SimplePDFViewer(stream, **options)
           viewer.navigate(1)
           viewer.render()
           text = "".join(viewer.canvas.strings)
       start = text.index("0142") + 4
       return text[start:start + 10]

.. doctest::

   >>> print(around())
   gFax (555)
   >>> print(around(unknown_glyph_policy="replace"))
   �Fax (555)
   >>> print(around(unknown_glyph_policy="replace", unknown_glyph_replacement="[?]"))
   [?]Fax (55
   >>> print(around(unknown_glyph_policy="escape"))
   \x67Fax (5
   >>> print(around(glyph_resolver=lambda info: "G", unknown_glyph_policy="raise"))
   GFax (555)
   >>> print(around(glyph_resolver=lambda info: None, unknown_glyph_policy="replace"))
   �Fax (555)
   >>> try:
   ...     around(unknown_glyph_policy="raise")
   ... except UnknownGlyphError as error:
   ...     print(error.glyph.code_hex, error.glyph.font_key)
   67 object:6:0
   >>> try:
   ...     around(unknown_glyph_policy="warn")
   ... except ValueError as error:
   ...     print(error)
   unknown_glyph_policy must be one of: legacy, diagnose, replace, escape, raise

For pipelines that must never silently accept an unresolved character::

  from pdfreader import SimplePDFViewer

  viewer = SimplePDFViewer(
      stream,
      glyph_resolver=resolve_glyph,
      unknown_glyph_policy="raise",
  )

For searchable output where a visible placeholder is more useful::

  from pdfreader import SimplePDFViewer

  viewer = SimplePDFViewer(
      stream,
      unknown_glyph_policy="replace",
      unknown_glyph_replacement="[unknown]",
  )

All resolver and policy behavior is opt-in. Existing applications that do not
pass these options keep the legacy output. See the :doc:`api/viewer` reference
for the complete records and constructor parameters. Continue with
:doc:`large-files` when processing many pages or large documents, or with
:doc:`malformed-pdfs` when parsing fails before text extraction begins.
