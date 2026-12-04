"""Generator for ``doc/examples/pdfs/encrypted-board-memo.pdf``.

Story: a one-page, entirely fictional confidential memo from the (invented)
Harbourlight Community Garden Cooperative about its spring seed order. The
file is protected with the PDF Standard security handler; the user password
is ``qwerty`` and the owner password is a different, equally fictional value.

Corner cases covered (they replace the third-party ``encrypted-with-qwerty.pdf``
that the documentation used before):

* Standard security handler, /V 4 /R 4, 128-bit key, AES-128 (``AESV2``) crypt
  filter named ``StdCF`` used for both streams (/StmF) and strings (/StrF).
  This is the revision that ``StandardSecurityHandlerV4`` in
  ``pdfreader/securityhandler.py`` implements (issue 33, "Add encrypted
  documents support", released in 0.1.6).
* A non-empty user password: opening without a password, with the empty
  password or with a wrong one raises ``InvalidPasswordError``; the owner
  password also authenticates.
* Classic cross-reference table, trailer with /Encrypt, /Info and an /ID array
  whose two halves are equal; the /Encrypt dictionary is the last object of the
  file and its /O and /U hex strings must stay unencrypted.
* Content stream, a form XObject and the /Info strings are encrypted per
  object (key derived from object and generation numbers); streams are
  Flate-compressed first, encrypted second. The content stream /Length is an
  indirect reference to a separate integer object.
* The text is written with TJ arrays whose kerning splits words into many
  small fragments, so the viewer returns many short strings (joined by the
  documentation examples) rather than one string per line.
* Page, Pages and Resources are separate indirect objects; /P is -4 (all
  permissions, bit pattern of the reference writer).

Historical issues protected: #33 (encrypted documents support: key
derivation, AES decryption and the InvalidPasswordError contract). PR #94 /
issue #70 fixed an encrypted file whose xref-stream lacked an entry; this
sample uses a classic table and therefore does not exercise that fix, which
stays covered by the unit tests.

Consumers: ``doc/tutorial.rst``, ``doc/cli.rst``, ``doc/pdf-compatibility.rst``,
``doc/examples/task-recipes.rst``, ``doc/examples/extract_page_text.rst`` and
``pdfreader/test_encrypted_sample.py``.

Everything is deterministic: fixed file ID, fixed AES initialisation vectors
derived from object numbers, fixed zlib settings.
"""
import hashlib
import struct

from Crypto.Cipher import AES, ARC4

from scripts.example_pdfs.writer import PDFBuilder, flate

OUTPUT = "doc/examples/pdfs/encrypted-board-memo.pdf"

USER_PASSWORD = b"qwerty"
OWNER_PASSWORD = b"harbourlight-owner-only"
PERMISSIONS = -4
PADDING = bytes.fromhex(
    "28bf4e5e4e758a4164004e56fffa01082e2e00b6d0683e802f0ca9fe6453697a")
FILE_ID = hashlib.md5(b"harbourlight seed order memo").digest()

TITLE = "Spring seed order"
LINES = [
    ("F2", 20, 72, 700, "Harbourlight Community Garden Cooperative"),
    ("F1", 11, 72, 676, "CONFIDENTIAL - board members only"),
    ("F1", 12, 72, 640, "To: the board of directors"),
    ("F1", 12, 72, 622, "From: Marit Oakhaven, treasurer"),
    ("F1", 12, 72, 604, "Subject: spring seed order and budget"),
    ("F1", 12, 72, 560,
     "The cooperative will place one bulk seed order for all forty-two plots "
     "before the end of March."),
    ("F1", 12, 72, 542,
     "The quote from Fernwood Seed Supply totals 1,180 credits, which is "
     "within the approved budget."),
    ("F1", 12, 72, 524,
     "Please reply to the treasurer at treasurer@example.org by Friday."),
]


def _md5(*parts):
    h = hashlib.md5()
    for part in parts:
        h.update(part)
    return h.digest()


def _owner_value():
    # Algorithm 3 (revision 3 and later): the /O entry.
    digest = _md5((OWNER_PASSWORD + PADDING)[:32])
    for _ in range(50):
        digest = _md5(digest)
    key = digest[:16]
    value = (USER_PASSWORD + PADDING)[:32]
    for i in range(20):
        value = ARC4.new(bytes(b ^ i for b in key)).encrypt(value)
    return value


def _file_key(owner):
    # Algorithm 2 (revision 3 and later).
    digest = _md5((USER_PASSWORD + PADDING)[:32], owner,
                  struct.pack("<l", PERMISSIONS), FILE_ID)
    for _ in range(50):
        digest = _md5(digest[:16])
    return digest[:16]


def _user_value(key):
    # Algorithm 5: the /U entry (16 significant bytes, zero padded).
    value = ARC4.new(key).encrypt(_md5(PADDING, FILE_ID))
    for i in range(1, 20):
        value = ARC4.new(bytes(b ^ i for b in key)).encrypt(value)
    return value + b"\x00" * 16


def _encrypt(key, number, data):
    # AES-128 CBC with PKCS#7 padding; the IV is derived, not random.
    object_key = _md5(key, struct.pack("<L", number)[:3], b"\x00\x00",
                      b"sAlT")[:16]
    iv = _md5(b"harbourlight-iv", struct.pack("<L", number))
    padding = 16 - len(data) % 16
    data = data + bytes([padding]) * padding
    return iv + AES.new(object_key, AES.MODE_CBC, iv).encrypt(data)


class _Builder(PDFBuilder):
    """PDFBuilder that can write ``/Length N 0 R`` for selected streams."""

    def _stream_bytes(self, entries, data, extra=b""):
        marker = b"@LENGTHREF="
        if marker in entries:
            head, ref = entries.split(marker)
            return (b"<< " + head + b"/Length " + ref + b" 0 R >>\nstream\n" +
                    data + b"\nendstream")
        return PDFBuilder._stream_bytes(self, entries, data, extra)


def _pdf_string(text):
    return "(" + text.replace("\\", "\\\\").replace("(", "\\(").replace(
        ")", "\\)") + ")"


def _kerned(text):
    """Split ``text`` into small fragments joined by kerning adjustments."""
    parts = []
    index = 0
    sizes = (3, 2, 5, 1, 4)
    n = 0
    while index < len(text):
        size = sizes[n % len(sizes)]
        parts.append(_pdf_string(text[index:index + size]))
        index += size
        n += 1
    return "[" + " -12 ".join(parts) + "] TJ"


def _content():
    out = ["q 0.82 0.88 0.78 rg 72 688 468 3 re f Q", "q 1 0 0 1 72 585 cm /Rule Do Q"]
    for font, size, x, y, text in LINES:
        out.append("BT /%s %d Tf %d %d Td %s ET" % (font, size, x, y,
                                                     _kerned(text)))
    return "\n".join(out).encode("latin-1")


def build():
    owner = _owner_value()
    key = _file_key(owner)

    pdf = _Builder(version="1.6")
    info = pdf.reserve()
    page = pdf.reserve()
    pages = pdf.reserve()
    contents = pdf.reserve()
    contents_length = pdf.reserve()
    resources = pdf.reserve()
    rule = pdf.reserve()
    rule_length = pdf.reserve()
    font1 = pdf.reserve()
    font2 = pdf.reserve()
    catalog = pdf.reserve()
    encrypt = pdf.reserve()

    def strings(number, text):
        return "<" + _encrypt(key, number, text.encode("latin-1")).hex() + ">"

    pdf.set(info, "<< /Title %s /Author %s /Subject %s /Creator %s >>" % (
        strings(info, TITLE), strings(info, "Harbourlight treasurer"),
        strings(info, "Confidential board memo"),
        strings(info, "example generator")))
    pdf.set(page, "<< /Type /Page /Parent %d 0 R /Resources %d 0 R "
                  "/Contents %d 0 R /MediaBox [0 0 612 792] >>"
            % (pages, resources, contents))
    pdf.set(pages, "<< /Type /Pages /MediaBox [0 0 612 792] /Count 1 "
                   "/Kids [ %d 0 R ] >>" % page)

    body = _encrypt(key, contents, flate(_content()))
    pdf.add_stream("/Filter /FlateDecode @LENGTHREF=%d" % contents_length,
                   body, number=contents)
    pdf.set(contents_length, str(len(body)))

    form = b"0.35 0.55 0.30 RG 2 w 0 0 m 468 0 l S"
    body = _encrypt(key, rule, flate(form))
    pdf.add_stream("/Type /XObject /Subtype /Form /BBox [0 -2 468 2] "
                   "/Filter /FlateDecode @LENGTHREF=%d" % rule_length,
                   body, number=rule)
    pdf.set(rule_length, str(len(body)))

    pdf.set(resources, "<< /Font << /F1 %d 0 R /F2 %d 0 R >> "
                       "/XObject << /Rule %d 0 R >> >>" % (font1, font2, rule))
    pdf.set(font1, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
                   "/Encoding /WinAnsiEncoding >>")
    pdf.set(font2, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold "
                   "/Encoding /WinAnsiEncoding >>")
    pdf.set(catalog, "<< /Type /Catalog /Pages %d 0 R /Version /1.6 >>" % pages)
    pdf.set(encrypt,
            "<< /Filter /Standard /V 4 /R 4 /Length 128 "
            "/CF << /StdCF << /AuthEvent /DocOpen /CFM /AESV2 /Length 16 >> >> "
            "/StmF /StdCF /StrF /StdCF /O <%s> /U <%s> /P %d >>"
            % (owner.hex(), _user_value(key).hex(), PERMISSIONS))

    file_id = FILE_ID.hex().encode()
    trailer_extra = (b"/Encrypt %d 0 R /ID [<" % encrypt + file_id + b"> <" +
                     file_id + b">] ")
    return pdf.build(root=catalog, info=info, trailer_extra=trailer_extra,
                     file_id=False)
