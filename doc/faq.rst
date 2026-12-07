.. meta::
   :description: Answers to common pdfreader questions: scanned PDFs, text order, passwords, large files and memory, garbled or missing characters, and Python versions.
   :og:title: pdfreader FAQ: common questions about extracting PDF text in Python
   :og:description: Short answers with links for scanned PDFs, reading order, encrypted files, memory use, and unknown glyphs.
   :og:site_name: pdfreader documentation
   :og:type: article

Frequently asked questions
==========================

Short answers to the questions that come up most often. Each answer links to
the guide with working examples.

Can pdfreader extract text from a scanned PDF?
----------------------------------------------

Only if the PDF contains a text layer. pdfreader decodes text that is encoded
in the file; it does not perform OCR. For image-only pages, extract the page
images (see :doc:`images`) and send them to an OCR engine. The OCR fallback
pattern is in :doc:`examples/integration-recipes`.

Why is extracted text not in visual reading order?
--------------------------------------------------

pdfreader returns text in PDF content-stream order, which is the order the
producing application wrote it. Multi-column layouts, tables, and headers can
therefore appear interleaved. pdfreader does not reconstruct lines, columns, or
tables, and the canvas carries no text positions. Layout-aware extraction is
tracked in `issue #187 <https://github.com/maxpmaxp/pdfreader/issues/187>`_.
See :doc:`examples/document_vs_viewer` and :doc:`comparison` for alternatives.

How do I extract text with positions?
-------------------------------------

Not supported yet (`issue #187
<https://github.com/maxpmaxp/pdfreader/issues/187>`_). Workaround:
``viewer.canvas.text_content`` keeps the positioning operators (``Td``, ``Tm``,
``TL``, ``Tf``) between the decoded strings, so you can parse them and track
the text matrix yourself. Expect to handle ``TJ`` kerning, ``cm`` transforms,
and form XObjects on your own.

How do I open a password-protected PDF?
---------------------------------------

Pass the password as a ``str`` (encoded as the encryption revision of the
file requires, see :ref:`compat-encryption`) or as already encoded ``bytes``,
which are used exactly as given, when you create the document or viewer:
``PDFDocument(stream, password="...")`` or ``SimplePDFViewer(stream,
password="...")``. Any other type, such as an ``int``, raises ``TypeError``,
and ``None`` means no password. A wrong or missing password raises
:class:`~pdfreader.exceptions.InvalidPasswordError`; files protected only by
the empty user password open without an option. The standard security handler
is supported for encryption revisions 2, 3 (RC4), 4 (RC4 or AES-128), 5 and 6
(AES-256, revision 6 being the PDF 2.0 scheme). Other revisions raise
:class:`~pdfreader.exceptions.UnsupportedEncryptionError`. The
command line accepts ``--password``, ``--password-file`` and
``--password-env`` (:doc:`cli`). The :doc:`tutorial` shows a complete example.

My text is garbled or characters are missing. What now?
-------------------------------------------------------

The font probably lacks a Unicode mapping for some glyph codes (Symbol and
ZapfDingbats fonts without a ``ToUnicode`` map are a common case). Collect
structured unknown-glyph diagnostics, then either supply a document-local glyph
resolver or choose an explicit unknown-glyph policy. The steps are in
:doc:`text-extraction`. From the command line, add ``--diagnostics`` (see
:doc:`cli`).

How do I process very large PDFs without running out of memory?
---------------------------------------------------------------

Combine three opt-in tools: bounded caches
(:class:`~pdfreader.CacheLimits`, see :doc:`large-files`), page-at-a-time
streaming that releases each page after you consume it (:doc:`streaming`), and
an optional sidecar index that speeds up repeated opens
(:doc:`persistent-index`).

Should I use PDFDocument or SimplePDFViewer?
--------------------------------------------

Use :class:`~pdfreader.document.PDFDocument` for low-level access to the
catalog, page tree, indirect objects, streams, and metadata. Use
:class:`~pdfreader.viewer.SimplePDFViewer` when you want decoded page content:
text, images, forms, and annotations. :doc:`examples/document_vs_viewer`
compares them with examples.

Can I use pdfreader from the command line or in a pipeline?
-----------------------------------------------------------

Yes. The ``pdfreader`` command (also ``python -m pdfreader``) writes
human-readable or versioned JSON reports and can read a PDF from standard
input. See :doc:`cli` for the JSON contract and exit behavior.

What should I do with a PDF that fails to parse?
------------------------------------------------

Catch :class:`~pdfreader.exceptions.PDFException` (the base of the public
hierarchy) and read its structured context fields instead of parsing message
text. :doc:`malformed-pdfs` explains how to decide whether to preserve, reject,
or route the file elsewhere.

Which Python versions are supported?
------------------------------------

pdfreader is tested on Python 3.6 through Python 3.14 (``python_requires
>= 3.6``) and does not support Python 2. See :doc:`installation`.

How do I get form field values?
-------------------------------

Use ``document.form_fields``, a read-only list with one entry per interactive
(AcroForm) field: its qualified name, type, value, default value, flags, choice
options and the page and rectangle of its widgets (:doc:`forms`)::

  for field in document.form_fields:
      print(field.name, field.field_type, field.value)

Values are decoded and inherited attributes are resolved. Nothing is filled,
validated or rendered, and XFA data is only reported (``document.form.has_xfa``),
not read. Do not confuse these fields with ``canvas.forms``, which holds *form
XObjects* (reusable drawing streams), see :doc:`examples/extract_form_text`.

How do I read attachments?
--------------------------

``document.attachments`` lists the embedded files: the catalog name tree, file
attachment annotations and ``/AF`` associated files, with their names,
description, MIME type, declared size, dates, checksum and relationship. The
bytes are decoded only when you ask, under a size limit, and a difference from
the declared size or checksum is reported, not trusted::

  for item in document.attachments:
      if item.has_embedded_data:
          data = item.read(max_bytes=10 * 1024 * 1024)

pdfreader never writes a file: the safe extraction example in
:doc:`attachments` shows how to make a plain, unique file name from an
untrusted one. ``document.portfolio`` describes the schema of a PDF portfolio.

How do I check a signature?
---------------------------

pdfreader never verifies a signature, but it reports what the file stores about
each one: ``document.signatures`` lists the signed fields and document
timestamps with the filter, signer name, reason, location, signing time, the
raw ``/Contents`` and the certificates it holds, and says whether the signed
byte range reaches the end of the file (:doc:`signatures`). All of it is
reported as stored; checking the signature, the digest or the certificate chain
needs a cryptography library.

Can it extract vector graphics or PDF 2.0 features?
---------------------------------------------------

Vector paths are not extracted (`issue #108
<https://github.com/maxpmaxp/pdfreader/issues/108>`_). PDF 2.0 files with the
2.0 header are recognized and the AES-256 encryption of PDF 2.0 (revision 6)
opens, but other PDF 2.0 features are not implemented.

Is it safe to parse untrusted files?
------------------------------------

The parser bounds nesting depth, the objects and cross-reference sections it
scans, the work of its recovery scan and the size a filter may decode. Damaged
files are either repaired (see ``document.recovery``) or raise a
:class:`~pdfreader.exceptions.PDFException`, apart from the rare built-in
exceptions described in :doc:`malformed-pdfs` (:doc:`safety-limits`; the limits can be lowered with
:class:`~pdfreader.SafetyLimits`). The limits do not bound CPU time: do not
parse untrusted files in-process without your own time and memory limits,
preferably in a separate process.

Can I copy or pickle pages and other document objects?
------------------------------------------------------

``copy.copy()`` and ``copy.deepcopy()`` work on the objects a document returns
(pages, dictionaries, arrays, streams): the copy is independent of the original
but still belongs to the same open document. They cannot be pickled, because
they refer to the open file; pickling raises ``TypeError``. To keep data,
extract the values you need into plain Python objects, or use
:meth:`PDFDocument.build(obj, lazy=False) <pdfreader.document.PDFDocument.build>`
for a copy with every indirect reference resolved (a reference that leads back
to an object being built stays a reference).

Is pdfreader thread-safe?
-------------------------

No. Use one document or viewer (and its file object) per thread; see
:doc:`large-files`.

Does pdfreader edit, merge, or render PDFs?
-------------------------------------------

No. It is a read-only parser and extractor. It does not create, edit, split,
merge, rasterize, or convert PDF files.

Where do I report a bug or ask a question?
------------------------------------------

Open an issue on `GitHub <https://github.com/maxpmaxp/pdfreader/issues>`_. When
you report a parsing problem, include a minimal non-confidential PDF that
reproduces it and the pdfreader and Python versions. See
:doc:`pdf-compatibility` for reporting guidance.
