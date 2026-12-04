.. meta::
   :description: pdfreader CLI reference: extract PDF text, metadata, links and image descriptors as text or JSON, select pages, read stdin, and use exit codes in scripts and CI.
   :og:title: pdfreader command-line interface: extract PDF text and metadata as JSON
   :og:description: Reference for the pdfreader command: options, JSON schema, exit statuses, and copy-pasteable shell, jq and CI examples.
   :og:site_name: pdfreader documentation
   :og:type: article

pdfreader command-line interface: extract PDF text and metadata
================================================================

The ``pdfreader`` command prints a read-only report about a PDF: version, page
count, document metadata, decoded text, image descriptors and link
annotations for each selected page. ``python -m pdfreader`` runs the same
program. The command is a thin layer over
:class:`~pdfreader.viewer.SimplePDFViewer`; it does not rasterize pages, run
OCR, or call another PDF engine.

Use it to check a file from a shell, to feed text or metadata to ``jq`` and
other tools, or to gate a CI step on whether a PDF can be read. For anything
more specific, use the Python API (:doc:`tutorial`).

The examples on this page were run against the sample files in
``doc/examples/pdfs`` of the repository. In the commands below,
``annotated-garden-notice.pdf`` is a one-page notice with three links, and
``library-annual-report.pdf`` has 12 pages.

Install and run
---------------

Installing the package puts a ``pdfreader`` script on your path
(see :doc:`installation`)::

  pip install pdfreader
  pdfreader --version

.. code-block:: console

  $ pdfreader --version
  pdfreader 0.2.0

Synopsis::

  pdfreader [-h] [--json] [--pages SPEC] [--diagnostics] [--cache-stats]
            [-o PATH] [--version] [input]

.. list-table::
   :header-rows: 1
   :widths: 24 76

   * - Argument
     - Meaning
   * - ``input``
     - Path to a PDF, or ``-`` for standard input. Default: ``-``, so a
       command with no input argument waits for a PDF on standard input. Only
       one input is accepted.
   * - ``--json``
     - Write the versioned JSON report instead of the text report.
   * - ``--pages SPEC``
     - One-based pages to include, for example ``1,3-5``. Default: all pages.
   * - ``--diagnostics``
     - Collect unresolved-glyph diagnostics while rendering.
   * - ``--cache-stats``
     - Include document and viewer cache statistics.
   * - ``-o PATH``, ``--output PATH``
     - Write the report to ``PATH`` instead of standard output. ``-`` means
       standard output. Default: ``-``.
   * - ``--version``
     - Print the version and exit with status 0.

There is no option to supply a password; see :ref:`cli-encrypted`.

Read a file
-----------

.. code-block:: console

  $ pdfreader annotated-garden-notice.pdf
  pdfreader report
  PDF version: 1.3
  Pages: 1
  Selected pages: 1
  Metadata:
    CreationDate: 2023-03-14T09:15:00+00:00
    Creator: Gardenpress
    ModDate: 2023-03-14T09:15:00+00:00
    Producer: Fictional OS Version 12.1 (Build 12A100) PDFContext
    Title: Marrowfield spring planting notice

  Page 1:
  Text:
  Ready for Spring Planting?Marrowﬁeld Society invites every neighbour to the spring ...
  Images:
    none
  Inline images:
    none
  Annotations:
    Link -> http://www.example.org/marrowfield
    Link -> http://example.com
    Link -> mailto:plots@example.org

The text of the page was shortened above; the real output contains all of it.
The text report is meant for people. Parse the JSON report in scripts.

Text fragments are joined as the content stream yields them, without added
spaces or newlines, so adjacent words can run together (``Planting?Marrowﬁeld``
above). See :doc:`text-extraction` for how text is assembled and what the
library cannot do.

Select pages
------------

``--pages`` takes a comma-separated list of one-based page numbers and
inclusive ranges. The report lists the pages in ascending order, without
duplicates, whatever order you write them in.

.. code-block:: console

  $ pdfreader --json --pages 4,1,3-4 library-annual-report.pdf | jq -c '.selected_pages, .document.page_count'
  [1,3,4]
  12

``document.page_count`` is always the size of the whole document, not the
number of selected pages. Rejected specifications exit with status 2:

.. code-block:: console

  $ pdfreader --pages 0 annotated-garden-notice.pdf
  pdfreader: invalid page selection '0'; page numbers start at 1
  $ pdfreader --pages 3-1 annotated-garden-notice.pdf
  pdfreader: invalid page selection '3-1'; ranges must be ascending and positive
  $ pdfreader --pages 1- annotated-garden-notice.pdf
  pdfreader: invalid page selection '1-'; use one-based ranges such as 3-5
  $ pdfreader --pages 5 annotated-garden-notice.pdf
  pdfreader: page 5 does not exist (document has 1 page)

Open-ended ranges such as ``2-`` and negative numbers are not supported.

Standard input and output files
-------------------------------

A PDF can be piped in. The whole stream is read into memory first, so this is
not suited to very large files (see :doc:`large-files`). The report records
``"input": {"kind": "stdin"}`` instead of a path.

.. code-block:: console

  $ cat annotated-garden-notice.pdf | pdfreader --json - | jq -c .input
  {"kind":"stdin"}

``-o`` writes the report to a file, encoded as UTF-8 with ``\n`` line endings.
The file is written only after the report has been built, so a failed read
does not leave a partial report. The output path must not be the input file:

.. code-block:: console

  $ pdfreader --json -o report.json annotated-garden-notice.pdf
  $ pdfreader -o annotated-garden-notice.pdf annotated-garden-notice.pdf
  pdfreader: output path must differ from the input PDF

Exit statuses
-------------

.. list-table::
   :header-rows: 1
   :widths: 10 30 60

   * - Status
     - Meaning
     - Typical causes
   * - ``0``
     - Success
     - The report was written. A PDF with damaged stream data can still exit
       0; see :ref:`cli-stderr`.
   * - ``1``
     - Read or parse failure
     - Empty or non-PDF input, missing header or ``startxref``, a truncated
       file, an encrypted PDF that needs a password, or any other error
       raised while reading the PDF.
   * - ``2``
     - Usage or I/O failure
     - Unknown option or extra argument (reported by ``argparse``), invalid
       or out-of-range ``--pages``, input path missing, unreadable or a
       directory, output path invalid or equal to the input, or a failure
       writing the output (including a closed pipe).

No other statuses are produced by the command itself. Messages go to standard
error as ``pdfreader: <message>``, and never include paths, passwords or PDF
content. Status 1 messages are deliberately generic: they do not name the
exception class. To see the exact cause, open the file with the Python API and
read :doc:`malformed-pdfs`.

.. code-block:: console

  $ pdfreader missing.pdf
  pdfreader: opening input file does not exist          # exit 2
  $ pdfreader empty.pdf
  pdfreader: unable to read PDF input; check the PDF format and retry   # exit 1
  $ pdfreader encrypted-board-memo.pdf
  pdfreader: unable to read PDF input; check the PDF format and retry   # exit 1
  $ pdfreader --bogus annotated-garden-notice.pdf
  usage: pdfreader [-h] [--json] [--pages SPEC] [--diagnostics] [--cache-stats]
                   [-o PATH] [--version]
                   [input]
  pdfreader: error: unrecognized arguments: --bogus   # exit 2

The same statuses are returned by :func:`pdfreader.cli.main`, which you can
call from Python and which accepts an argument list:

.. doctest::

  >>> import contextlib, io, json
  >>> from pdfreader.cli import main
  >>> path = os.path.join(samples_dir, 'annotated-garden-notice.pdf')
  >>> with contextlib.redirect_stdout(io.StringIO()) as out:
  ...     status = main(['--json', path])
  >>> status
  0
  >>> json.loads(out.getvalue())['schema_version']
  2
  >>> main(['--pages', '5', path])
  2
  >>> main([os.path.join(samples_dir, 'missing.pdf')])
  2

(The messages for the last two calls are printed to standard error, which this
page does not capture.)

.. _cli-encrypted:

Encrypted PDFs
--------------

The command has no ``--password`` option and always tries the empty password.
A PDF that needs a user password therefore fails with status 1 and the generic
read-failure message shown above. A file that is encrypted but opens with an
empty password is read normally.

To read a password-protected PDF, use the Python API, which accepts a
``password`` argument. Catch :class:`~pdfreader.exceptions.InvalidPasswordError`
to tell a wrong password from other failures:

.. doctest::

  >>> from pdfreader.exceptions import InvalidPasswordError
  >>> path = os.path.join(samples_dir, 'encrypted-board-memo.pdf')
  >>> try:
  ...     with open(path, 'rb') as stream:
  ...         PDFDocument(stream)
  ... except InvalidPasswordError as error:
  ...     print(error)
  The PDF password is incorrect or access is not permitted.
  >>> with open(path, 'rb') as stream:
  ...     PDFDocument(stream, password='qwerty').header.version
  '1.6'

See the encrypted-file section of :doc:`tutorial` for the viewer variant.

JSON report
-----------

``--json`` writes one JSON document, indented, with sorted keys and a final
newline, in UTF-8. NaN and infinity never appear. Top-level keys:

``schema``
  Always ``"pdfreader.cli"``.
``schema_version``
  Integer version of this report contract. Currently ``2``.
``input``
  Only ``kind`` (``"file"`` or ``"stdin"``); the path is not copied into the
  report.
``document``
  ``pdf_version`` (string such as ``"1.3"``), ``page_count`` (whole document)
  and ``metadata`` (see :doc:`metadata`).
``selected_pages``
  The one-based page numbers included in ``pages``.
``pages``
  One object per selected page, with ``number``, ``text``, ``strings``,
  ``grouped_strings``, ``images``, ``inline_images``, ``forms`` and
  ``annotations``. ``text`` includes the text of each stored Form XObject
  once; image names found inside a form stay nested under ``forms``.
``diagnostics``
  ``null`` unless ``--diagnostics`` is used; otherwise a list of unresolved
  glyph records.
``cache_statistics``
  ``null`` unless ``--cache-stats`` is used; otherwise an object with the keys
  ``canvases``, ``decoder``, ``document`` and ``pages``.

Image entries have dimensions, PDF image properties, encoded byte length and
a SHA-256 digest of the encoded bytes. Image bytes are never included.
Annotation entries have ``subtype``, ``rect`` and, when present, ``action`` and
``destination``; a link URI is included when it is valid UTF-8. Other binary
values, such as byte strings in metadata, are replaced by an object with
``type: "bytes"``, ``length`` and ``sha256``. Streams are replaced by
``{"type": "stream", "length": N}``. Nested values deeper than five levels
are replaced by ``{"type": "<class name>"}``.

The key set and meanings are stable within one ``schema_version``. An
incompatible change will use a new integer.

Number encoding
~~~~~~~~~~~~~~~

PDF integers are written as JSON integers. PDF real numbers are parsed as
:class:`decimal.Decimal` and written as JSON **strings**, so exact decimal
values survive. A single array can mix both. In ``annotated-garden-notice.pdf`` the link
rectangles are:

.. code-block:: console

  $ pdfreader --json annotated-garden-notice.pdf | jq -c '.pages[0].annotations[0].rect'
  [72,"644.6397","210.88","658.9997"]

Convert before doing arithmetic. With ``jq``, ``map(tonumber)`` accepts both
forms because ``tonumber`` leaves numbers unchanged:

.. code-block:: console

  $ pdfreader --json annotated-garden-notice.pdf | jq -c '.pages[0].annotations[0].rect | map(tonumber)'
  [72,644.6397,210.88,658.9997]

In Python, use ``float(x)`` or ``Decimal(str(x))`` for each element. The same
rule applies to any other numeric PDF value in the report, such as image
``width`` or ``bits_per_component`` when a producer writes them as reals.
Metadata dates are ISO 8601 strings when the PDF date was fully parseable;
shortened dates stay as the original string (:doc:`metadata`).

Recipes for scripts and CI
--------------------------

These recipes need `jq <https://jqlang.org/>`_ for JSON processing. The
outputs shown are real.

Count pages:

.. code-block:: console

  $ pdfreader --json library-annual-report.pdf | jq '.document.page_count'
  12

Extract the text of page 1 only:

.. code-block:: console

  $ pdfreader --json --pages 1 annotated-garden-notice.pdf | jq -r '.pages[0].text'
  Ready for Spring Planting?Marrowﬁeld Society invites every neighbour ...

Read the document title:

.. code-block:: console

  $ pdfreader --json annotated-garden-notice.pdf | jq -r '.document.metadata.Title'
  Marrowfield spring planting notice

List every link target on every page:

.. code-block:: console

  $ pdfreader --json annotated-garden-notice.pdf | jq -r '.pages[].annotations[].action.uri // empty'
  http://www.example.org/marrowfield
  http://example.com
  mailto:plots@example.org

Extract all text into a file, one file per PDF:

.. code-block:: console

  $ for f in *.pdf; do pdfreader --json "$f" | jq -r '.pages[].text' > "${f%.pdf}.txt"; done

In a pipeline, ``jq`` hides the exit status of ``pdfreader``. Use
``set -o pipefail`` (bash), or write the report to a file first and check the
status explicitly. This CI step fails the build when any PDF cannot be read:

.. code-block:: bash

  #!/usr/bin/env bash
  set -euo pipefail
  status=0
  for f in docs/*.pdf; do
    if ! pdfreader --json -o /dev/null "$f"; then
      echo "unreadable PDF: $f" >&2
      status=1
    fi
  done
  exit "$status"

Checking a single file by status alone:

.. code-block:: console

  $ pdfreader --json -o /dev/null annotated-garden-notice.pdf; echo "exit=$?"
  exit=0
  $ pdfreader --json -o /dev/null empty.pdf; echo "exit=$?"
  pdfreader: unable to read PDF input; check the PDF format and retry
  exit=1

Remember that exit 0 means the report was produced, not that the PDF is
valid; see :doc:`malformed-pdfs`.

Diagnostics and cache statistics
--------------------------------

Unresolved-glyph records are collected only on request, so default extraction
keeps the library's normal cost. ``lantern-lane-menu-fonts.pdf`` uses a font whose
character code cannot be mapped to Unicode:

.. code-block:: console

  $ pdfreader --json --diagnostics lantern-lane-menu-fonts.pdf | jq -c '.diagnostics[] | {font_name, code_hex, count, page_numbers}'
  {"font_name":"BBBBBB+LanternOrnaments","code_hex":"67","count":3,"page_numbers":[1,2,3]}

Each record also has ``font_key``, ``font_subtype``, ``font_encoding``,
``cid``, ``gid``, ``resource_names`` and ``contexts_truncated``. A non-empty
list means some text could not be decoded; see :doc:`text-extraction`. In the
text report the same records appear under ``Diagnostics:``.

Cache counters come from the viewer's cache API:

.. code-block:: console

  $ pdfreader --json --cache-stats lantern-lane-menu-fonts.pdf | jq -c '.cache_statistics | keys'
  ["canvases","decoder","document","pages"]

.. _cli-stderr:

Standard error, logging and pipes
---------------------------------

Standard output carries only the report. Three things can still appear on
standard error or change what a pipe sees:

* **Library logging.** pdfreader logs through Python's :mod:`logging`
  module. Some filters log with ``exception`` when a stream cannot be decoded
  and then carry on, and Python prints those records to standard error even
  though no handler is configured. The command then exits 0 with that page's
  text empty or incomplete. With a copy of ``annotated-garden-notice.pdf`` in which ten
  bytes of the page content stream were overwritten:

  .. code-block:: console

    $ pdfreader corrupt-stream.pdf > report.txt; echo "exit=$?"
    Skipping broken stream
    Traceback (most recent call last):
      File ".../pdfreader/filters/flate.py", line 22, in decode
        data = zlib.decompress(data)
    zlib.error: Error -3 while decompressing data: invalid distance too far back
    exit=0

  The ``Text:`` section of that report is ``(none)``. To keep logs out of a
  pipeline, redirect: ``pdfreader --json file.pdf 2>pdfreader.log``. To treat
  such a file as a failure, check that ``text`` is non-empty, or capture stderr
  and fail if it is not empty.

* **Closed pipes.** If the reader exits early, for example ``| head``, the
  write fails and the command reports it and exits with status 2. In a pipe
  the status you see is the last command's unless ``pipefail`` is set:

  .. code-block:: console

    $ pdfreader --json library-annual-report.pdf | head -c 20
    {
      "cache_statistic
    pdfreader: writing standard output failed: Broken pipe

  The report is written in one piece, so use ``-o`` and read the file when you
  only need part of a large report.

* **Argument errors.** ``argparse`` prints the usage text to standard error and
  exits with status 2.

Limits
------

* Read-only: no editing, password input, OCR, rasterizing or form filling.
* The report is built in memory before anything is written. A large document
  with all pages selected produces a large report; use ``--pages`` to bound it.
* Text order follows the content stream, not the visual layout.
* Status 1 hides the specific cause. Use the Python API to see the exception
  class and its ``context`` (:doc:`malformed-pdfs`).

For the Python equivalents of everything above, start with :doc:`tutorial`,
:doc:`metadata` and :doc:`text-extraction`.
