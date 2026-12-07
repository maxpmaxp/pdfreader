.. meta::
   :description: pdfreader CLI reference: extract PDF text, metadata, links and image descriptors as text or JSON, select pages, read stdin, and use exit codes in CI.
   :og:title: pdfreader command-line interface: extract PDF text and metadata as JSON
   :og:description: Reference for the pdfreader command: options, JSON schema, exit statuses, and copy-pasteable shell, jq and CI examples.
   :og:site_name: pdfreader documentation
   :og:type: article

pdfreader command-line interface: extract PDF text and metadata
================================================================

The ``pdfreader`` command prints a read-only report about a PDF: version, page
count, document metadata, decoded text, image descriptors and annotations for
each selected page. ``python -m pdfreader`` runs the same
program. The command is a thin layer over
:class:`~pdfreader.viewer.SimplePDFViewer`; it does not rasterize pages, run
OCR, or call another PDF engine.

Use it to check a file from a shell, to feed text or metadata to ``jq`` and
other tools, or to gate a CI step on whether a PDF can be read. For anything
more specific, use the Python API (:doc:`tutorial`). Jump to: :ref:`options
<cli-options>`, :ref:`exit statuses <cli-exit-statuses>`, :ref:`JSON report
<cli-json>`, :ref:`recipes <cli-recipes>`.

The examples on this page were run against the sample files in
``doc/examples/pdfs`` of the repository. In the commands below,
``annotated-garden-notice.pdf`` is a one-page notice with three links, and
``library-annual-report.pdf`` has 12 pages.

Install and run
---------------

.. _cli-options:

Installing the package puts a ``pdfreader`` script on your path
(see :doc:`installation`)::

  pip install pdfreader
  pdfreader --version

.. code-block:: console

  $ pdfreader --version
  pdfreader 0.3.0

The command prints the name and the installed version (``0.3.0`` is the
version of the latest release at the time of writing).

Synopsis::

  pdfreader [-h] [--json] [--pages SPEC] [--diagnostics] [--cache-stats]
            [--password PASSWORD | --password-file PATH | --password-env NAME]
            [-v] [-o PATH] [--version] [input]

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
     - One-based pages to include, for example ``1,3-5``. Default: all pages
       (an empty value is an error). See `Select pages`_.
   * - ``--diagnostics``
     - Collect unresolved-glyph diagnostics while rendering.
   * - ``--cache-stats``
     - Include document and viewer cache statistics. In the text report they
       appear under ``Cache statistics:`` as indented JSON.
   * - ``--password-file PATH``
     - Read the password of an encrypted PDF from ``PATH``. See
       :ref:`cli-encrypted`.
   * - ``--password-env NAME``
     - Read the password of an encrypted PDF from the environment variable
       ``NAME``.
   * - ``--password PASSWORD``
     - Give the password on the command line. Visible to other users in
       process listings and kept in shell history; prefer one of the two
       options above. The three password options are mutually exclusive.
   * - ``-v``, ``--verbose``
     - Show the library's log messages on standard error: ``-v`` for
       warnings, ``-vv`` for debug output with tracebacks. Without it they are
       discarded; see :ref:`cli-stderr`.
   * - ``-o PATH``, ``--output PATH``
     - Write the report to ``PATH`` instead of standard output. ``-`` means
       standard output. Default: ``-``.
   * - ``--version``
     - Print the version and exit with status 0.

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

Each page lists ``Images:`` (image XObjects) and ``Inline images:`` as
``xobject img0 148x200 (386 bytes, sha256 ...)`` lines, and ``Annotations:`` as
``<subtype> -> <uri>`` for links or as compact JSON for other annotations.
``Text:`` shows ``(none)`` when a page has no text.

Text fragments are joined as the content stream yields them, without added
spaces or newlines, so adjacent words can run together (``Planting?Marrowﬁeld``
above). See :doc:`text-extraction` for how text is assembled and what the
library cannot do.

Select pages
------------

``--pages`` takes a comma-separated list of one-based page numbers and
inclusive ranges. Page numbers are plain ASCII digits (no sign, underscore
or other script's digits). Spaces and tabs around items are ignored. The report lists the pages in ascending order, without
duplicates, whatever order you write them in. Ranges are checked against the
page count before they are expanded, so an absurd one such as
``1-999999999`` is rejected at once with the usage error below.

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
  $ pdfreader --pages 1-999999999 annotated-garden-notice.pdf
  pdfreader: page 2 does not exist (document has 1 page)

Open-ended ranges such as ``2-``, negative or signed numbers (``-2``,
``+2``), numbers written with underscores (``1_0``) or non-ASCII digits, empty
list items (``1,,2``), an empty specification (``--pages ""``) and
non-numeric items are rejected with a similar message. A specification longer
than 80 characters is shortened with ``...`` in that message. The
pages are taken from the document's page tree, so ``--pages`` limits the work
as well as the report.

Standard input and output files
-------------------------------

A PDF can be piped in. The whole stream is read into memory first, so this is
not suited to very large files (see :doc:`large-files`). The report records
``"input": {"kind": "stdin"}`` instead of a path.

.. code-block:: console

  $ cat annotated-garden-notice.pdf | pdfreader --json - | jq -c .input
  {"kind":"stdin"}

``-o`` writes the report to a file, encoded as UTF-8 with ``\n`` line endings.
Without ``-o`` the report goes to standard output in that stream's encoding;
if it cannot represent a character in the report (for example
``PYTHONIOENCODING=ascii``), the command exits with status 2 and
``writing standard output failed: text encoding error``. Use ``-o`` for a
guaranteed UTF-8 file.
The file is written only after the report has been built, so a failed read
does not leave a partial report. A report that cannot be encoded as UTF-8
(a lone surrogate in a string) is refused with status 2 before the file is opened,
so an existing file is left untouched. The output path must not be the input
file, including when the PDF is read from standard input from that file:

.. code-block:: console

  $ pdfreader --json -o report.json annotated-garden-notice.pdf
  $ pdfreader -o annotated-garden-notice.pdf annotated-garden-notice.pdf
  pdfreader: output path must differ from the input PDF

Exit statuses
-------------

.. _cli-exit-statuses:

The statuses are a stable contract. Scripts may branch on them; any status
not listed here is not produced by the command.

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
     - Other read failure
     - The generic fallback: any failure while reading that is not
       classified as ``3`` or ``4`` (an unexpected error, or an operating
       system error while reading the PDF).
   * - ``2``
     - Usage or I/O failure
     - Unknown option or extra argument (reported by ``argparse``), invalid
       or out-of-range ``--pages``, input path missing, unreadable or a
       directory, an unreadable password file or unset password variable,
       output path invalid or equal to the input, a failure writing the
       output file (including a missing output directory or a full disk),
       standard output or standard input (``-``) that was closed before the
       command started (``standard output is closed``), or standard output that
       cannot encode the report.
   * - ``3``
     - Encrypted PDF
     - The PDF needs a password and none was given, the given password is
       wrong, or the PDF uses encryption that pdfreader does not support
       (:class:`~pdfreader.exceptions.EncryptionException`).
   * - ``4``
     - Malformed PDF
     - Empty or non-PDF input, missing header or ``startxref``, a truncated
       or corrupted file, or any other
       :class:`~pdfreader.exceptions.PDFException` raised while reading.
   * - ``141``
     - Output pipe closed
     - Standard output was closed by the reader, for example ``| head``
       (128 plus ``SIGPIPE``, the status shells report for a process killed
       by that signal). Nothing is printed. Not used for ``-o`` files.

Messages go to standard error as ``pdfreader: <message>``, and never include
paths, passwords or PDF content. Messages for statuses ``1`` and ``4`` are
deliberately generic: they do not name the exception class. To see the exact
cause, open the file with the Python API and read :doc:`malformed-pdfs`.
A script that treats every read failure alike should test for non-zero rather
than for ``1`` alone, because encrypted (``3``) and malformed (``4``) files have
their own statuses.

.. code-block:: console

  $ pdfreader missing.pdf
  pdfreader: opening input file does not exist          # exit 2
  $ pdfreader empty.pdf
  pdfreader: the PDF is malformed or damaged and cannot be parsed   # exit 4
  $ pdfreader encrypted-board-memo.pdf
  pdfreader: the PDF is encrypted and needs a password; use --password-file or --password-env   # exit 3
  $ pdfreader --password wrong encrypted-board-memo.pdf
  pdfreader: the supplied password is incorrect or access is not permitted   # exit 3
  $ pdfreader --bogus annotated-garden-notice.pdf
  usage: pdfreader [-h] [--json] [--pages SPEC] [--diagnostics] [--cache-stats]
                   [--password PASSWORD | --password-file PATH | --password-env NAME]
                   [-v] [-o PATH] [--version]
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

Without a password option the command tries the empty password, so an
encrypted file that opens with an empty password is read normally. A PDF that
needs a user password exits with status 3. Supply the password in one of three
ways:

.. code-block:: console

  $ printf '%s\n' 'qwerty' > password.txt && chmod 600 password.txt
  $ pdfreader --password-file password.txt encrypted-board-memo.pdf
  $ PDF_PASSWORD=qwerty pdfreader --password-env PDF_PASSWORD encrypted-board-memo.pdf
  $ pdfreader --password qwerty encrypted-board-memo.pdf

.. warning::

   A value given with ``--password`` is part of the command line. Other users
   of the machine can read it in the process list while the command runs, and
   your shell stores it in its history file. Use ``--password-file`` (a file
   only you can read) or ``--password-env`` (the value is not in the process
   arguments, though it is in the environment of the process) for anything but
   throwaway test files. A password that starts with ``-`` must be written
   ``--password=-value``.

The file given to ``--password-file`` holds the password on a single line in
UTF-8; the final line ending is removed and nothing else is trimmed. It is
limited to 64 KiB. A missing or unreadable file, a file with several lines and
an unset variable are usage errors (status 2). The password is never printed,
neither in messages nor in the report.

A wrong password also exits with status 3, with a message that tells it apart
from a missing one. The Python API accepts a ``password`` argument too, and
:class:`~pdfreader.exceptions.InvalidPasswordError` tells a wrong password from
other failures:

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
  >>> main(['--password-file', os.path.join(samples_dir, 'missing.txt'), path])
  2

See the encrypted-file section of :doc:`tutorial` for the viewer variant.

JSON report
-----------

.. _cli-json:

``--json`` writes one JSON document, indented, with sorted keys and a final
newline (UTF-8 when written with ``-o``). NaN and infinity never appear. Top-level keys:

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
``recovery``
  What the parser repaired to read the file, from
  :attr:`PDFDocument.recovery <pdfreader.document.PDFDocument.recovery>`:
  ``recovered`` (the cross-reference data was rebuilt), ``objects_scanned``,
  ``bytes_scanned``, ``dropped`` and ``events`` (each with ``kind``,
  ``reason``, ``offset``, ``object_ref``, ``objects`` and ``bytes_scanned``).
  The events are empty for a well-formed file. It was added in 0.4.0 without a
  new ``schema_version``, because adding a key is compatible.
  The human report lists the events under ``Recovery:`` only when there are
  some.

Image entries have ``kind`` (``"xobject"`` or ``"inline"``), ``name`` (XObject)
or ``index`` (inline), ``width``, ``height``, ``bits_per_component``,
``color_space``, ``filter``, ``image_mask``, ``encoded_bytes`` and
``encoded_sha256`` (SHA-256 of the encoded bytes). Image bytes are never
included. Each entry of ``forms`` has a ``name`` and the same keys as a page
(``text``, ``strings``, ``grouped_strings``, ``images``, ``inline_images`` and
nested ``forms``).
Annotation entries have ``subtype``, ``rect`` and, when present, ``action``
(``type``, and ``uri`` or ``destination``) and ``destination``; a link URI is
included when it is valid UTF-8. A ``destination`` (the ``/Dest`` entry or the
``/D`` entry of an action) keeps the shape of the PDF value, but a page is
never expanded: an explicit destination such as ``[page, /XYZ, left, top,
zoom]`` is a list whose first item is the page's ``indirect_reference`` object
(the page object number, not a page index) followed by the fit name and its
parameters, for example ``[{"type": "indirect_reference", "number": 119,
"generation": 0}, "Fit"]``. A remote destination keeps its integer page index.
A named destination is a string. Indirect references become
``{"type": "indirect_reference", "number": N, "generation": G}``. Other binary
values are replaced by an object with
``type: "bytes"``, ``length`` and ``sha256``. Streams are replaced by
``{"type": "stream", "length": N}``. Nested values deeper than five levels
are replaced by ``{"type": "<class name>"}``.

The meanings of the keys are stable within one ``schema_version``, and keys are
only ever added (ignore keys you do not know). An incompatible change will use a
new integer.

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

This encoding is deliberate and is part of ``schema_version`` ``2``. Writing
reals as JSON numbers would change the type of existing fields for every
consumer (a break that requires a new ``schema_version``) and would round
values that a decimal string keeps exactly. The rule is therefore the same
everywhere: integers are numbers, reals are strings.

In Python, use ``float(x)`` or ``Decimal(str(x))`` for each element. The same
rule applies to any other numeric PDF value in the report, such as image
``width`` or ``bits_per_component`` when a producer writes them as reals.
Metadata strings are decoded text and metadata dates are ISO 8601 strings
when the PDF date could be parsed; any other date stays as the original string
(:doc:`metadata`).

Recipes for scripts and CI
--------------------------

.. _cli-recipes:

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
  pdfreader: the PDF is malformed or damaged and cannot be parsed
  exit=4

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
  and then carry on, so the command exits 0 with that page's text empty or
  incomplete. The command discards these records by default, so standard error
  carries only the command's own messages. Use ``-v`` to see them as one
  line each (level name, then message; warnings and errors), or ``-vv`` for
  debug output including tracebacks and very verbose parser messages. With a copy of
  ``annotated-garden-notice.pdf`` in which ten bytes of the page content
  stream were overwritten:

  .. code-block:: console

    $ pdfreader corrupt-stream.pdf > report.txt; echo "exit=$?"
    exit=0
    $ pdfreader -v corrupt-stream.pdf > report.txt; echo "exit=$?"
    pdfreader: ERROR: Skipping broken stream
    exit=0

  The ``Text:`` section of that report is ``(none)``. To treat such a file as
  a failure, run with ``-v`` and fail if standard error is not empty, or check
  that ``text`` is non-empty. The ``pdfreader`` logger's handlers are restored
  when the command returns, so calling :func:`pdfreader.cli.main` from your
  own program does not change your logging setup.

* **Closed pipes.** If the reader has exited when the report is written, for
  example ``| true``, the command stops quietly with status 141. The report is
  written in one piece, so a reader such as ``head -c 20`` that exits only
  after reading the first bytes often does not cause an error when the whole
  report fits in the pipe buffer (about 64 KiB on Linux): the status is then 0.
  In a pipe the status you see is the last command's unless ``pipefail`` is
  set:

  .. code-block:: console

    $ pdfreader --json library-annual-report.pdf | true; echo "${PIPESTATUS[0]}"
    141

  Use ``-o`` and read the file when you only need part of a large report. A
  failure while writing an ``-o`` file is a usage error (status 2).

* **Closed standard streams.** With standard output closed (for example
  ``pdfreader --json report.pdf >&-``) the command exits with status 2 and
  ``pdfreader: standard output is closed; use -o to write a file``; use ``-o``
  to write a file instead. With standard error closed the command still works
  and its exit status is unchanged, but its messages are dropped.

* **Argument errors.** ``argparse`` prints the usage text to standard error and
  exits with status 2.

Limits
------

* Read-only: no editing, OCR, rasterizing or form filling.
* The report is built in memory before anything is written. A large document
  with all pages selected produces a large report; use ``--pages`` to bound it.
* Text order follows the content stream, not the visual layout.
* Closing standard output (``>&-``) is not recognised as a closed pipe: the
  command reports status 1.
* Statuses 1 and 4 hide the specific cause. Use the Python API to see the exception
  class and its ``context`` (:doc:`malformed-pdfs`).

For the Python equivalents of everything above, start with :doc:`tutorial`,
:doc:`metadata` and :doc:`text-extraction`.
