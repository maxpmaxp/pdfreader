"""Generator for ``doc/examples/pdfs/signed-seed-agreement.pdf``.

Story: a one-page, entirely fictional seed-sharing agreement between the
(invented) Harbourlight Community Garden Cooperative and Fernwood Seed Supply,
signed by the cooperative's treasurer.

The file shows what the structure of a signed PDF looks like. The signature is
**not real**: ``/Contents`` holds a hand-built CMS ``SignedData`` skeleton (the
outer DER structure, one placeholder "certificate" that is only a DER sequence
of text, no signer information and no cryptographic signature), zero padded to
a fixed size as signing tools do. It is only good for exercising pdfreader's
metadata extraction, and no verifier would accept it.

Corner cases covered:

* A signature field (``/FT /Sig``) that is also its widget annotation and
  holds a ``/V`` signature dictionary in its own indirect object, next to an
  unsigned signature field that must not be reported.
* ``/Filter /Adobe.PPKLite``, ``/SubFilter /adbe.pkcs7.detached``, ``/Name``,
  ``/Reason``, ``/Location``, ``/ContactInfo`` and ``/M``.
* ``/ByteRange`` of four numbers written in a fixed-width placeholder and
  patched after the file was laid out, so that the two ranges surround exactly
  the ``/Contents`` hexadecimal string and reach the last byte of the file.

Consumers: ``doc/signatures.rst``, ``doc/faq.rst``, ``pdfreader/test_signatures.py``.
"""
from scripts.example_pdfs.writer import PDFBuilder

OUTPUT = "doc/examples/pdfs/signed-seed-agreement.pdf"

#: size of the signature value in bytes (the hexadecimal string is twice as long)
CONTENTS_SIZE = 1024


def _der(tag, body):
    length = len(body)
    if length < 0x80:
        head = bytes([tag, length])
    else:
        encoded = length.to_bytes((length.bit_length() + 7) // 8, "big")
        head = bytes([tag, 0x80 | len(encoded)]) + encoded
    return head + body


def cms_skeleton():
    """A CMS ``SignedData`` skeleton with one placeholder certificate."""
    sha256 = _der(0x30, _der(0x06, bytes.fromhex("608648016503040201")) + b"\x05\x00")
    signed_data = _der(0x30, b"".join([
        _der(0x02, b"\x01"),                                            # version
        _der(0x31, sha256),                                             # digestAlgorithms
        _der(0x30, _der(0x06, bytes.fromhex("2a864886f70d010701"))),   # encapContentInfo
        _der(0xA0, _der(0x30, _der(0x0C, b"placeholder certificate, not a real one"))),
        _der(0x31, b""),                                                # signerInfos
    ]))
    return _der(0x30, _der(0x06, bytes.fromhex("2a864886f70d010702")) +
                _der(0xA0, signed_data))


def build():
    value = cms_skeleton()
    hexadecimal = (value + b"\x00" * (CONTENTS_SIZE - len(value))).hex().upper()

    pdf = PDFBuilder(version="1.7")
    info = pdf.reserve()
    page = pdf.reserve()
    pages = pdf.reserve()
    font = pdf.reserve()
    contents = pdf.reserve()
    signed_field = pdf.reserve()
    unsigned_field = pdf.reserve()
    signature = pdf.reserve()
    catalog = pdf.reserve()

    pdf.set(info, "<< /Title (Seed sharing agreement) /Author (Harbourlight treasurer) "
                  "/CreationDate (D:20240312091500Z) /Producer (example generator) >>")
    pdf.set(font, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
                  "/Encoding /WinAnsiEncoding >>")
    text = [
        (18, 72, 700, "Seed sharing agreement"),
        (12, 72, 660, "Harbourlight Community Garden Cooperative and Fernwood Seed Supply"),
        (12, 72, 640, "agree to share one bulk seed order for the forty-two plots."),
        (12, 72, 600, "Signed for the cooperative by its treasurer below."),
    ]
    stream = "\n".join("BT /F1 %d Tf %d %d Td (%s) Tj ET" % line for line in text)
    pdf.add_stream("", stream.encode("latin-1"), number=contents)
    pdf.set(page, "<< /Type /Page /Parent %d 0 R /MediaBox [0 0 612 792] "
                  "/Resources << /Font << /F1 %d 0 R >> >> /Contents %d 0 R "
                  "/Annots [%d 0 R %d 0 R] >>"
            % (pages, font, contents, signed_field, unsigned_field))
    pdf.set(pages, "<< /Type /Pages /Kids [%d 0 R] /Count 1 >>" % page)
    pdf.set(signed_field,
            "<< /Type /Annot /Subtype /Widget /FT /Sig /T (Treasurer) /F 132 "
            "/Rect [72 500 272 560] /P %d 0 R /V %d 0 R >>" % (page, signature))
    pdf.set(unsigned_field,
            "<< /Type /Annot /Subtype /Widget /FT /Sig /T (Supplier) /F 132 "
            "/Rect [300 500 500 560] /P %d 0 R >>" % page)
    # The ByteRange placeholder is patched below; the spaces keep its width.
    pdf.set(signature,
            "<< /Type /Sig /Filter /Adobe.PPKLite /SubFilter /adbe.pkcs7.detached "
            "/ByteRange [0 %-10d %-10d %-10d] /Contents <%s> "
            "/Name (Marit Oakhaven) /Reason (I approve this agreement) "
            "/Location (Harbourlight garden shed) "
            "/ContactInfo (treasurer@example.org) /M (D:20240312101500+01'00') >>"
            % (0, 0, 0, hexadecimal))
    pdf.set(catalog, "<< /Type /Catalog /Pages %d 0 R "
                     "/AcroForm << /Fields [%d 0 R %d 0 R] /SigFlags 3 >> >>"
            % (pages, signed_field, unsigned_field))
    data = bytearray(pdf.build(root=catalog, info=info))

    start = data.index(b"<" + hexadecimal.encode("ascii") + b">")
    end = start + len(hexadecimal) + 2
    old = b"/ByteRange [0 %-10d %-10d %-10d]" % (0, 0, 0)
    new = b"/ByteRange [0 %-10d %-10d %-10d]" % (start, end, len(data) - end)
    position = data.index(old)
    data[position:position + len(old)] = new
    return bytes(data)
