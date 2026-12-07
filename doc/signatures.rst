.. meta::
   :description: Read digital signature metadata from a PDF in Python with pdfreader: signer, reason, time, byte range, coverage of the file. Nothing is verified.
   :og:title: Read PDF signature metadata with pdfreader
   :og:description: List the signed signature fields and document timestamps of a PDF and check whether the signed byte range reaches the end of the file. Metadata is reported as stored and is never verified.
   :og:site_name: pdfreader documentation
   :og:type: article

Read PDF signature metadata with pdfreader
==========================================

Read this page to list the digital signatures of a PDF and to see what each of
them says about itself: who signed, why, where, when, and which bytes of the
file the signature claims to cover.
:attr:`~pdfreader.document.PDFDocument.signatures` returns one
:class:`~pdfreader.signatures.Signature` per signed signature field.

.. warning::

   **Nothing is verified.** pdfreader reports the values the file stores. It
   does not check that the signature matches the signed bytes, does not
   compute or compare digests, does not validate certificates or certificate
   chains, and does not check revocation or timestamp authorities. The signer
   name, reason, location and time are claims made by whoever created the
   signature. A ``Signature`` with ``covers_whole_file`` set is not a valid
   signature, and a file that shows signatures here is not thereby trusted.
   Use a cryptographic validator for trust decisions.

List the signatures
-------------------

Keep the binary file open while the document is in use. The bundled
``signed-seed-agreement.pdf`` is a fictional agreement with one signed field
and one unsigned field; its signature value is a hand-built placeholder, not a
real signature:

.. doctest::

  >>> with open(os.path.join(samples_dir, 'signed-seed-agreement.pdf'), 'rb') as stream:
  ...     document = PDFDocument(stream)
  ...     for signature in document.signatures:
  ...         print(signature.field_name, '|', signature.name)
  ...         print(signature.sub_filter, '|', signature.reason, '|', signature.location)
  ...         print(signature.signing_time)
  Treasurer | Marit Oakhaven
  adbe.pkcs7.detached | I approve this agreement | Harbourlight garden shed
  2024-03-12 10:15:00+01:00

The list is built again on every access, in the order of the AcroForm field
tree, followed by signatures that only the catalog ``/Perms`` entry
(``/DocMDP``, ``/DocTimeStamp``) refers to. A signature dictionary that two
places refer to is listed once. Signature fields that have no ``/V`` value are
unsigned and are not listed. Usage-rights signatures (``/UR3``) are not
listed either. The list is empty when the document has no signatures, and
:class:`~pdfreader.exceptions.NavigationException` is raised once the document
is closed.

What a Signature holds
----------------------

``field_name``
  The fully qualified name of the field: the partial names (``/T``) from the
  top of the field tree down to the field, joined with ``.``. ``None`` for a
  signature that no named field holds.

``filter``, ``sub_filter``
  The ``/Filter`` and ``/SubFilter`` names, for instance ``Adobe.PPKLite`` and
  ``adbe.pkcs7.detached``, ``ETSI.CAdES.detached`` or ``ETSI.RFC3161``.

``name``, ``reason``, ``location``, ``contact_info``
  The ``/Name``, ``/Reason``, ``/Location`` and ``/ContactInfo`` text strings,
  decoded like :doc:`metadata` values. ``None`` when missing or not a string.

``signing_time``, ``signing_time_raw``
  ``/M`` as a :class:`datetime.datetime` (naive when the date has no offset)
  and the decoded text of the entry. ``signing_time`` is ``None`` when ``/M``
  is missing or is not a PDF date. It is the time the signer wrote into the
  file, not a trusted timestamp.

``is_doc_timestamp``
  ``True`` for a document timestamp: ``/Type /DocTimeStamp`` or
  ``/SubFilter /ETSI.RFC3161``.

``contents``
  The ``/Contents`` bytes (a CMS or PKCS #7 object for the usual filters)
  without the zero padding that follows it. The padding is removed by reading
  the length of the outer BER element, with a definite length or with an
  indefinite length (``30 80`` ... end-of-contents ``00 00``); when
  ``/Contents`` is not one well-formed element, trailing zero bytes are
  removed. Not interpreted any further.

``certificates``, ``has_certificate``
  The DER bytes of the certificates found in the ``certificates`` set of the
  CMS ``SignedData`` in ``/Contents`` and in the ``/Cert`` entry (duplicates
  removed). ``has_certificate`` is true when there is at least one. Only the
  container is read, not the certificate. Use a certificate library to
  parse them. The CMS container may use BER definite or indefinite lengths
  (including nested indefinite elements and segmented ``OCTET STRING``
  content); each certificate is returned as the bytes stored in the file, so
  it is DER only if the writer encoded it as DER; only its outer length is
  looked at. A certificate whose own outer length is indefinite is not DER
  and is left out. Nesting deeper than 32
  indefinite levels, more than 100000 elements inside indefinite elements,
  more than 16 MiB, a missing end-of-contents or any other malformed
  structure yields no certificates, never an error. When the end-of-contents
  octets of the outer element are missing and zero padding follows, the
  padding reads as those octets.

``byte_range``
  The ``/ByteRange`` numbers as a tuple; empty when missing or not an array of
  integers.

Does the signature cover the whole file?
----------------------------------------

A signature protects the bytes named by ``/ByteRange``: two ranges that
surround the ``/Contents`` string. Anything outside them was not signed, so
the useful structural question is whether the ranges reach the end of the
file or whether something (typically an incremental update) was appended
afterwards. pdfreader answers it from the stored numbers and the file bytes,
without any cryptography:

``byte_range_valid``
  ``/ByteRange`` holds four non-negative integers, the second range ends inside
  the file, the ranges do not overlap, and the gap between them is exactly the
  ``/Contents`` string, ``<...>`` including its delimiters (white
  space inside the hexadecimal string is ignored; a literal ``(...)`` string
  is never valid; a gap longer than 16 MiB is
  not read and counts as invalid).

``signed_length``
  The offset where the second range ends, or ``None`` when ``byte_range_valid``
  is false.

``trailing_bytes``
  The number of file bytes after ``signed_length`` (``None`` when
  ``byte_range_valid`` is false). More than zero means data follows the signed
  range: an incremental update, or other bytes such as a trailing newline
  added by a transport.

``covers_whole_file``
  ``byte_range_valid`` is true, the first range starts at byte 0 and
  ``trailing_bytes`` is zero.

Offsets count from the first byte of the file, as ``/ByteRange`` does.

.. doctest::

  >>> with open(os.path.join(samples_dir, 'signed-seed-agreement.pdf'), 'rb') as stream:
  ...     signature = PDFDocument(stream).signatures[0]
  >>> signature.byte_range
  (0, 1215, 3265, 625)
  >>> signature.byte_range_valid, signature.covers_whole_file, signature.trailing_bytes
  (True, True, 0)
  >>> signature.has_certificate, len(signature.certificates)
  (True, 1)

Appending even one byte makes the answer ``False`` while the numbers stay
valid; this is how to notice a document that changed after signing (a
legitimate incremental update such as a second signature looks the same):

.. doctest::

  >>> import io
  >>> with open(os.path.join(samples_dir, 'signed-seed-agreement.pdf'), 'rb') as stream:
  ...     data = stream.read()
  >>> appended = PDFDocument(io.BytesIO(data + b'% added later\n')).signatures[0]
  >>> appended.byte_range_valid, appended.covers_whole_file, appended.trailing_bytes
  (True, False, 14)

Encrypted and damaged files
---------------------------

The strings of a signature dictionary are decrypted with the document password
like any other string; ``/Contents`` is never encrypted and is read as stored
(:ref:`compat-encryption`). The scan is bounded and follows the library's
conventions for damaged files (:doc:`malformed-pdfs`): a signature field tree
is followed for at most 64 levels and 100000 nodes and a node reached twice is
visited once; a missing, null or wrongly typed entry gives ``None``, an empty
tuple or ``False`` for the matching attribute instead of an exception; a field
object that cannot be read is skipped with a logged warning and the others are
still listed.

Read-only boundary
------------------

pdfreader does not create or alter signatures, does not extract the signed
bytes for you, does not parse certificates (subject, issuer, validity) and
does not verify anything (see the warning above). Trust-chain validation,
revocation and timestamp-authority checks are left to a cryptographic
validator. For the object model see :doc:`api/document`; for a comparison with other libraries
see :doc:`comparison`.
