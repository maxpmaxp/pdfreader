"""Generator for ``doc/examples/pdfs/allotment-plot-request.pdf``.

Story: a two-page plot request form of the (invented) Willowbrook Allotment
Society. Every name, address and value is fictional.

The file is an interactive AcroForm (not a set of Form XObjects) written from
scratch, so it shows the structure the reader has to follow, with one field of
each kind:

* A hierarchy: the non-terminal field ``applicant`` holds the terminal fields
  ``name`` (a text field that is also its own widget annotation, a "merged"
  field/widget dictionary), ``email`` (value, default value and ``/MaxLen``)
  and ``city``, whose value is a UTF-16 text string with a non-ASCII letter.
* ``/FT`` and ``/V`` inherited: the radio group ``plot_size`` carries ``/FT
  /Btn``, the radio flags and the value ``/Medium`` once, and its three widget
  annotations (``/Kids`` without ``/T``) inherit them.
* A check box with ``/Yes`` and ``/Off`` appearance states and ``/AS``.
* A combo box whose ``/Opt`` entries are export value and display text pairs,
  a multi-select list box whose ``/V`` is an array and whose ``/Opt`` entries
  are plain strings, on the second page.
* A required, comb-formatted ``/MaxLen`` text field with the password flag,
  a multi-line text field, a push button and an unsigned signature field.
* ``/NeedAppearances true`` and no ``/XFA`` entry.

Consumers: ``doc/forms.rst``, ``pdfreader/test_forms.py``.
"""
from scripts.example_pdfs.writer import PDFBuilder

OUTPUT = "doc/examples/pdfs/allotment-plot-request.pdf"

# /Ff bits (ISO 32000-1): 1 read only, 2 required, 13 multiline, 14 password,
# 16 radio, 17 pushbutton, 18 combo, 22 multi select, 25 comb
READ_ONLY, REQUIRED, MULTILINE, PASSWORD = 1, 2, 1 << 12, 1 << 13
RADIO, PUSHBUTTON, COMBO, MULTI_SELECT, COMB = 1 << 15, 1 << 16, 1 << 17, 1 << 21, 1 << 24


def utf16(text):
    return "<FEFF" + text.encode("utf-16-be").hex().upper() + ">"


def build():
    pdf = PDFBuilder(version="1.7")
    info = pdf.reserve()
    page1 = pdf.reserve()
    page2 = pdf.reserve()
    pages = pdf.reserve()
    font = pdf.reserve()
    content1 = pdf.reserve()
    content2 = pdf.reserve()
    name = pdf.reserve()
    email = pdf.reserve()
    city = pdf.reserve()
    applicant = pdf.reserve()
    newsletter = pdf.reserve()
    plot_size = pdf.reserve()
    radios = [pdf.reserve() for _ in range(3)]
    location = pdf.reserve()
    code = pdf.reserve()
    comments = pdf.reserve()
    submit = pdf.reserve()
    crops = pdf.reserve()
    signature = pdf.reserve()
    catalog = pdf.reserve()

    pdf.set(info, "<< /Title (Plot request form) /Author (Willowbrook Allotment Society) "
                  "/CreationDate (D:20240501090000Z) /Producer (example generator) >>")
    pdf.set(font, "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
                  "/Encoding /WinAnsiEncoding >>")

    def page_text(number, lines):
        stream = "\n".join("BT /F1 %d Tf %d %d Td (%s) Tj ET" % line for line in lines)
        pdf.add_stream("", stream.encode("latin-1"), number=number)

    page_text(content1, [
        (18, 72, 720, "Plot request form"),
        (11, 72, 690, "Willowbrook Allotment Society - fictional example form"),
        (11, 72, 660, "Name"), (11, 72, 630, "E-mail"), (11, 72, 600, "City"),
        (11, 72, 570, "Send me the newsletter"), (11, 72, 540, "Plot size"),
        (11, 72, 480, "Preferred area"), (11, 72, 450, "Member code"),
        (11, 72, 420, "Comments"),
    ])
    page_text(content2, [
        (18, 72, 720, "Plot request form, page 2"),
        (11, 72, 690, "Crops you plan to grow"), (11, 72, 560, "Signature"),
    ])

    on = pdf.add_stream("/Type /XObject /Subtype /Form /BBox [0 0 14 14]", b"0 g 2 2 10 10 re f")
    off = pdf.add_stream("/Type /XObject /Subtype /Form /BBox [0 0 14 14]", b"")
    ap_yes = "/AP << /N << /Yes %d 0 R /Off %d 0 R >> >>" % (on, off)

    def refs(*numbers):
        return " ".join("%d 0 R" % number for number in numbers)

    pdf.set(page1, "<< /Type /Page /Parent %d 0 R /MediaBox [0 0 612 792] "
                   "/Resources << /Font << /F1 %d 0 R >> >> /Contents %d 0 R /Annots [%s] >>"
            % (pages, font, content1, refs(name, email, city, newsletter, *radios) + " "
               + refs(location, code, comments)))
    pdf.set(page2, "<< /Type /Page /Parent %d 0 R /MediaBox [0 0 612 792] "
                   "/Resources << /Font << /F1 %d 0 R >> >> /Contents %d 0 R "
                   "/Annots [%d 0 R %d 0 R %d 0 R] >>"
            % (pages, font, content2, submit, crops, signature))
    pdf.set(pages, "<< /Type /Pages /Kids [%d 0 R %d 0 R] /Count 2 >>" % (page1, page2))

    widget = "/Type /Annot /Subtype /Widget /F 4 "
    pdf.set(applicant, "<< /T (applicant) /Kids [%d 0 R %d 0 R %d 0 R] /FT /Tx "
                       "/DA (/Helv 10 Tf 0 g) >>" % (name, email, city))
    pdf.set(name, "<< %s/Parent %d 0 R /T (name) /V (Ada Quillfeather) "
                  "/TU (Your full name) /Ff %d /Rect [150 655 400 675] /P %d 0 R >>"
            % (widget, applicant, REQUIRED, page1))
    pdf.set(email, "<< %s/Parent %d 0 R /T (email) /DV (member@example.org) "
                   "/V (ada@example.org) /MaxLen 40 /TM (member_email) /Q 1 "
                   "/Rect [150 625 400 645] /P %d 0 R >>" % (widget, applicant, page1))
    pdf.set(city, "<< %s/Parent %d 0 R /T (city) /V %s /Rect [150 595 400 615] >>"
            % (widget, applicant, utf16("Zürich")))
    pdf.set(newsletter, "<< %s/FT /Btn /T (newsletter) /V /Yes /AS /Yes %s "
                        "/Rect [300 566 314 580] /P %d 0 R >>" % (widget, ap_yes, page1))
    pdf.set(plot_size, "<< /FT /Btn /Ff %d /T (plot_size) /V /Medium /DV /Small "
                       "/Kids [%d 0 R %d 0 R %d 0 R] >>" % ((RADIO,) + tuple(radios)))
    for number, (state, x) in zip(radios, (("Small", 150), ("Medium", 230), ("Large", 310))):
        pdf.set(number, "<< %s/Parent %d 0 R /AS /%s /AP << /N << /%s %d 0 R /Off %d 0 R >> >> "
                        "/Rect [%d 536 %d 550] /P %d 0 R >>"
                % (widget, plot_size, state if state == "Medium" else "Off", state,
                   on, off, x, x + 14, page1))
    pdf.set(location, "<< %s/FT /Ch /Ff %d /T (area) /V (north) "
                      "/Opt [[(north) (North field)] [(south) (South field)] "
                      "[(river) (River bank)]] /Rect [150 476 400 496] /P %d 0 R >>"
            % (widget, COMBO, page1))
    pdf.set(code, "<< %s/FT /Tx /Ff %d /T (member_code) /MaxLen 6 /V (123456) "
                  "/Rect [150 446 300 466] /P %d 0 R >>"
            % (widget, REQUIRED | PASSWORD | COMB, page1))
    pdf.set(comments, "<< %s/FT /Tx /Ff %d /T (comments) /V (First line\\rSecond line) "
                      "/Rect [150 340 450 440] /P %d 0 R >>" % (widget, MULTILINE, page1))
    pdf.set(submit, "<< %s/FT /Btn /Ff %d /T (send) /MK << /CA (Send) >> "
                    "/Rect [72 500 160 530] /P %d 0 R >>" % (widget, PUSHBUTTON, page2))
    pdf.set(crops, "<< %s/FT /Ch /Ff %d /T (crops) /V [(beans) (kale)] "
                   "/Opt [(beans) (kale) (leeks) (squash)] /Rect [72 580 250 680] /P %d 0 R >>"
            % (widget, MULTI_SELECT, page2))
    pdf.set(signature, "<< %s/FT /Sig /T (member_signature) /Rect [72 480 272 540] "
                       "/P %d 0 R >>" % (widget, page2))
    fields = refs(applicant, newsletter, plot_size, location, code, comments, submit,
                  crops, signature)
    pdf.set(catalog, "<< /Type /Catalog /Pages %d 0 R /AcroForm << /Fields [%s] "
                     "/NeedAppearances true /DA (/Helv 0 Tf 0 g) "
                     "/DR << /Font << /Helv %d 0 R >> >> >> >>" % (pages, fields, font))
    return pdf.build(root=catalog, info=info)
