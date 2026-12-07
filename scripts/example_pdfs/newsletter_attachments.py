"""Generator for ``doc/examples/pdfs/harbour-newsletter-attachments.pdf``.

Story: a one-page newsletter of the (invented) Harbour Lane Community Garden
with the files its volunteers attached to it, in every place a PDF can keep them.

Corner cases covered:

* The catalog ``/Names /EmbeddedFiles`` name tree with a ``/Kids`` node and two
  leaves, ``/Limits`` included.
* Two different attachments with the same name (``minutes.txt``), one name with
  a Unicode ``/UF`` and a legacy ``/F`` that differ, and one with no metadata at
  all (only the embedded stream).
* Correct metadata (``/Size``, ``/CheckSum``, both dates, ``/Subtype``), a wrong
  declared size and a wrong checksum.
* A file specification that points to a web address and has no embedded data.
* A file attachment annotation (``/FS``) on the page, shared with the name tree
  so the same file is listed once with two sources.
* An associated file (``/AF`` on the catalog) with ``/AFRelationship``.
* A portfolio ``/Collection`` with a two field schema and ``/CI`` values.

Consumers: ``doc/attachments.rst``, ``pdfreader/test_attachments.py``.
"""
import hashlib

from scripts.example_pdfs.writer import PDFBuilder

OUTPUT = "doc/examples/pdfs/harbour-newsletter-attachments.pdf"

MINUTES_MARCH = b"Minutes, 12 March: the cooperative votes to buy forty bags of compost.\n"
MINUTES_APRIL = b"Minutes, 9 April: the tool shed roof is repaired; new padlock bought.\n"
ALLOTMENTS = b"plot,holder\n1,Marit Oakhaven\n2,Tobias Wren\n3,Ilse Fernhill\n"
SEED_LIST = b"beans, beets, kale, marigolds\n"
DRAFT_MAP = b"<svg xmlns='http://www.w3.org/2000/svg' width='10' height='10'/>\n"
DATA = b'{"issue": 14, "plots": 42}\n'
UNNAMED = b"a file with no metadata at all\n"


def _hex(data):
    return data.hex().upper()


def _utf16(text):
    return _hex(b"\xfe\xff" + text.encode("utf-16-be"))


def _params(data, size=None, checksum=None, created="D:20240312090000Z", modified=None):
    parts = ["/Size %d" % (len(data) if size is None else size)]
    parts.append("/CheckSum <%s>" % _hex(hashlib.md5(data).digest() if checksum is None else checksum))
    if created:
        parts.append("/CreationDate (%s)" % created)
    if modified:
        parts.append("/ModDate (%s)" % modified)
    return "/Params << %s >>" % " ".join(parts)


def build():
    pdf = PDFBuilder(version="1.7")
    info = pdf.reserve()
    page = pdf.reserve()
    pages = pdf.reserve()
    font = pdf.reserve()
    contents = pdf.reserve()
    catalog = pdf.reserve()
    names_root = pdf.reserve()
    leaf_a = pdf.reserve()
    leaf_b = pdf.reserve()
    annotation = pdf.reserve()

    def attach(subtype, data, params):
        entries = "/Type /EmbeddedFile %s%s" % (("/Subtype /%s " % subtype) if subtype else "", params)
        return pdf.add_stream(entries.strip(), data, flate_data=True)

    streams = {
        "march": attach("text#2Fplain", MINUTES_MARCH, _params(MINUTES_MARCH)),
        "april": attach("text#2Fplain", MINUTES_APRIL, _params(
            MINUTES_APRIL, modified="D:20240410120000+01'00'")),
        "csv": attach("text#2Fcsv", ALLOTMENTS, _params(ALLOTMENTS, size=len(ALLOTMENTS) + 9)),
        "seeds": attach("text#2Fplain", SEED_LIST, _params(SEED_LIST)),
        "map": attach("image#2Fsvg+xml", DRAFT_MAP, _params(DRAFT_MAP, checksum=hashlib.md5(b"old").digest())),
        "data": attach("application#2Fjson", DATA, _params(DATA)),
        "bare": attach(None, UNNAMED, ""),
    }
    items = {
        "march": pdf.add("<< /Type /CollectionItem /Subject (Meeting minutes) /Day (D:20240312000000Z) >>"),
        "april": pdf.add("<< /Type /CollectionItem /Subject (Meeting minutes) /Day (D:20240409000000Z) >>"),
    }

    def spec(body, stream_key=None, extra=""):
        embedded = (" /EF << /F %d 0 R >>" % streams[stream_key]) if stream_key else ""
        return pdf.add("<< /Type /Filespec %s%s %s >>" % (body, embedded, extra))

    specs = {
        "march": spec("/F (minutes.txt) /UF (minutes.txt) /Desc (March meeting)", "march",
                      "/CI %d 0 R" % items["march"]),
        "april": spec("/F (minutes.txt) /UF (minutes.txt) /Desc (April meeting)", "april",
                      "/CI %d 0 R" % items["april"]),
        "csv": spec("/F (allotments.csv) /UF (allotments.csv) /Desc (Who holds which plot)", "csv"),
        "seeds": spec("/F (seed-list.txt) /UF (seed-list.txt) /Desc (Seeds for the spring swap)", "seeds"),
        "map": spec("/F (draft map.svg) /UF <%s> /Desc (Draft plot map)" % _utf16("draft map \u00e9t\u00e9.svg"),
                    "map"),
        "data": spec("/F (newsletter.json) /UF (newsletter.json) /AFRelationship /Data "
                     "/Desc (Machine readable copy)", "data"),
        "bare": spec("", "bare"),
        "remote": spec("/FS /URL /F (https://example.org/harbour-lane/plans.pdf) /Desc (Plans kept on the web)"),
    }
    pdf.set(leaf_a, "<< /Limits [(a-march) (b-april)] /Names [(a-march) %d 0 R (b-april) %d 0 R] >>"
            % (specs["march"], specs["april"]))
    pdf.set(leaf_b, "<< /Limits [(c-csv) (z-bare)] /Names [(c-csv) %d 0 R (d-map) %d 0 R (e-remote) %d 0 R "
                    "(f-seeds) %d 0 R (z-bare) %d 0 R] >>"
            % (specs["csv"], specs["map"], specs["remote"], specs["seeds"], specs["bare"]))
    pdf.set(names_root, "<< /Kids [%d 0 R %d 0 R] >>" % (leaf_a, leaf_b))

    pdf.set(info, "<< /Title (Harbour Lane garden newsletter) /Author (Harbour Lane volunteers) "
                  "/CreationDate (D:20240412090000Z) /Producer (example generator) >>")
    pdf.set(font, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    text = [
        (18, 72, 700, "Harbour Lane Community Garden"),
        (12, 72, 670, "Newsletter 14: minutes, the plot list and the seed swap list are attached."),
        (12, 72, 650, "Open the paper clip for the seed list."),
    ]
    stream = "\n".join("BT /F1 %d Tf %d %d Td (%s) Tj ET" % line for line in text)
    pdf.add_stream("", stream.encode("latin-1"), number=contents)
    pdf.set(annotation, "<< /Type /Annot /Subtype /FileAttachment /Rect [72 600 90 620] /Name /PushPin "
                        "/Contents (Seed list) /FS %d 0 R /F 4 >>" % specs["seeds"])
    pdf.set(page, "<< /Type /Page /Parent %d 0 R /MediaBox [0 0 612 792] "
                  "/Resources << /Font << /F1 %d 0 R >> >> /Contents %d 0 R /Annots [%d 0 R] >>"
            % (pages, font, contents, annotation))
    pdf.set(pages, "<< /Type /Pages /Kids [%d 0 R] /Count 1 >>" % page)
    pdf.set(catalog, "<< /Type /Catalog /Pages %d 0 R /Names << /EmbeddedFiles %d 0 R >> /AF [%d 0 R] "
                     "/Collection << /Type /Collection /View /D /D (minutes.txt) /Schema << "
                     "/Type /CollectionSchema "
                     "/Subject << /Type /CollectionField /Subtype /S /N (Subject) /O 1 /V true >> "
                     "/Day << /Type /CollectionField /Subtype /D /N (Day) /O 2 /V true >> >> "
                     "/Sort << /S /Day /A true >> >> >>"
            % (pages, names_root, specs["data"]))
    return pdf.build(root=catalog, info=info)
