"""Interactive form fields (``PDFDocument.form`` and ``PDFDocument.form_fields``).

The files are written here from scratch and are fictional. The tests check what the
reader reports as stored; nothing is filled, validated or rendered.
"""
import io
import logging
import os
import types
import unittest
from unittest import mock

from . import AcroForm, FormField, FormOption, PDFDocument
from .exceptions import NavigationException, ParserLimitError
from . import forms
from .test_encryption_r6 import (
    FILE_ID, encrypt_data, encrypt_dictionary_text, make_encryption_values, prepare,
)

SAMPLE = os.path.join(
    os.path.dirname(os.path.dirname(__file__)),
    "doc", "examples", "pdfs", "allotment-plot-request.pdf",
)

READ_ONLY, REQUIRED, NO_EXPORT = 1, 2, 4
MULTILINE, PASSWORD, NO_TOGGLE, RADIO, PUSHBUTTON = 1 << 12, 1 << 13, 1 << 14, 1 << 15, 1 << 16
COMBO, EDIT, SORT, FILE_SELECT, MULTI_SELECT = 1 << 17, 1 << 18, 1 << 19, 1 << 20, 1 << 21
NO_SPELL, NO_SCROLL, COMB, RICH, COMMIT = 1 << 22, 1 << 23, 1 << 24, 1 << 25, 1 << 26


def assemble(objects, root=1, trailer_extra=b"", header=b"%PDF-1.7\n"):
    """A file with a classic cross-reference table from ``{number: body}``."""
    out = bytearray(header)
    offsets = {}
    for number in sorted(objects):
        offsets[number] = len(out)
        out += b"%d 0 obj\n" % number + objects[number] + b"\nendobj\n"
    size = max(objects) + 1
    start = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % size
    for number in range(1, size):
        if number in offsets:
            out += b"%010d 00000 n \n" % offsets[number]
        else:
            out += b"0000000000 65535 f \n"
    out += b"trailer\n<< /Size %d /Root %d 0 R %s >>\nstartxref\n%d\n%%%%EOF\n" % (
        size, root, trailer_extra, start)
    return bytes(out)


def form_file(extra, fields=b"10 0 R", annots=(b"", b""), acro=None, catalog_extra=b""):
    """A two-page file (objects 3 and 4) whose AcroForm lists ``fields``."""
    if acro is None:
        acro = b"/AcroForm << /Fields [%s] >>" % fields
    objects = {
        1: b"<< /Type /Catalog /Pages 2 0 R %s %s >>" % (acro, catalog_extra),
        2: b"<< /Type /Pages /Kids [3 0 R 4 0 R] /Count 2 >>",
        3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] %s >>" % (
            b"/Annots [%s]" % annots[0] if annots[0] else b""),
        4: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] %s >>" % (
            b"/Annots [%s]" % annots[1] if annots[1] else b""),
    }
    objects.update(extra)
    return assemble(objects)


def open_bytes(data, **kwargs):
    return PDFDocument(io.BytesIO(data), **kwargs)


def fields_of(data, **kwargs):
    return open_bytes(data, **kwargs).form_fields


def one(body, **kwargs):
    """The only field of a file whose field object 10 is ``body``."""
    fields = fields_of(form_file({10: body}, **kwargs))
    assert len(fields) == 1, fields
    return fields[0]


class SampleTests(unittest.TestCase):

    def setUp(self):
        self.stream = open(SAMPLE, "rb")
        self.addCleanup(self.stream.close)
        self.document = PDFDocument(self.stream)
        self.form = self.document.form

    def test_form_level_values(self):
        self.assertIsInstance(self.form, AcroForm)
        self.assertTrue(self.form.need_appearances)
        self.assertFalse(self.form.has_xfa)
        self.assertEqual(self.form.signature_flags, 0)
        self.assertEqual(self.form.default_appearance, "/Helv 0 Tf 0 g")
        self.assertFalse(self.form.truncated)
        self.assertEqual(len(self.form), 11)

    def test_names_and_types_in_tree_order(self):
        self.assertEqual(
            [(f.name, f.field_type) for f in self.form],
            [("applicant.name", "text"), ("applicant.email", "text"),
             ("applicant.city", "text"), ("newsletter", "checkbox"),
             ("plot_size", "radio"), ("area", "combo"), ("member_code", "text"),
             ("comments", "text"), ("send", "pushbutton"), ("crops", "list"),
             ("member_signature", "signature")])
        self.assertEqual(self.document.form_fields, list(self.form.fields))

    def test_text_fields(self):
        name = self.form.get("applicant.name")
        self.assertEqual((name.partial_name, name.pdf_type, name.value), ("name", "Tx", "Ada Quillfeather"))
        self.assertTrue(name.required)
        self.assertFalse(name.multiline)
        self.assertEqual(name.alternate_name, "Your full name")
        self.assertEqual(name.default_appearance, "/Helv 10 Tf 0 g")   # inherited from "applicant"
        email = self.form.get("applicant.email")
        self.assertEqual((email.value, email.default_value), ("ada@example.org", "member@example.org"))
        self.assertEqual((email.max_length, email.mapping_name, email.quadding), (40, "member_email", 1))
        self.assertEqual(self.form.get("applicant.city").value, "Zürich")
        code = self.form.get("member_code")
        self.assertTrue(code.required and code.comb and not code.password)
        self.assertEqual((code.max_length, code.value), (6, "123456"))
        comments = self.form.get("comments")
        self.assertTrue(comments.multiline)
        self.assertEqual(comments.value, "First line\rSecond line")

    def test_check_box_and_radio_group(self):
        box = self.form.get("newsletter")
        self.assertEqual((box.value, box.checked, box.export_values), ("Yes", True, ("Yes",)))
        radio = self.form.get("plot_size")
        self.assertTrue(radio.radio)
        self.assertEqual((radio.value, radio.default_value, radio.checked), ("Medium", "Small", True))
        self.assertEqual(radio.export_values, ("Small", "Medium", "Large"))
        self.assertEqual([w.appearance_state for w in radio.widgets], ["Off", "Medium", "Off"])
        self.assertEqual([w.on_state for w in radio.widgets], ["Small", "Medium", "Large"])

    def test_choices(self):
        combo = self.form.get("area")
        self.assertTrue(combo.combo)
        self.assertEqual(combo.value, "north")
        self.assertEqual(combo.selected_values, ("north",))
        self.assertEqual(combo.options[1], FormOption("south", "South field"))
        self.assertEqual(combo.options[1].label, "South field")
        crops = self.form.get("crops")
        self.assertTrue(crops.multi_select)
        self.assertFalse(crops.combo)
        self.assertEqual(crops.value, ("beans", "kale"))
        self.assertEqual(crops.selected_values, ("beans", "kale"))
        self.assertEqual([o.value for o in crops.options], ["beans", "kale", "leeks", "squash"])
        self.assertEqual([o.value == o.label for o in crops.options], [True] * 4)

    def test_widgets_and_pages(self):
        name = self.form.get("applicant.name")
        self.assertEqual(len(name.widgets), 1)
        self.assertEqual(name.widgets[0].page_number, 1)
        self.assertEqual(name.widgets[0].rect, (150.0, 655.0, 400.0, 675.0))
        self.assertEqual(self.form.get("send").widgets[0].page_number, 2)
        self.assertEqual(
            [f.name for f in self.form.fields_on_page(2)], ["send", "crops", "member_signature"])
        self.assertEqual(self.form.fields_on_page(3), ())

    def test_signature_field_is_a_type_only(self):
        field = self.form.get("member_signature")
        self.assertEqual((field.field_type, field.pdf_type, field.value), ("signature", "Sig", None))
        self.assertEqual(self.document.signatures, [])

    def test_a_new_object_each_time(self):
        self.assertIsNot(self.document.form, self.document.form)
        self.assertEqual(self.document.form_fields, self.document.form_fields)

    def test_closed_document(self):
        self.document.close()
        for attribute in ("form", "form_fields"):
            with self.assertRaises(NavigationException):
                getattr(self.document, attribute)


class SignatureConsistencyTests(unittest.TestCase):

    def test_signed_example_names_match_signatures(self):
        path = os.path.join(os.path.dirname(SAMPLE), "signed-seed-agreement.pdf")
        with open(path, "rb") as stream:
            document = PDFDocument(stream)
            fields = document.form_fields
            self.assertEqual([(f.name, f.field_type) for f in fields],
                             [("Treasurer", "signature"), ("Supplier", "signature")])
            self.assertEqual([s.field_name for s in document.signatures], ["Treasurer"])
            self.assertEqual(document.form.signature_flags, 3)


class FieldTypeTests(unittest.TestCase):

    def kind(self, ft, flags=0):
        return one(b"<< /T (f) %s /Ff %d >>" % (ft, flags)).field_type

    def test_types(self):
        self.assertEqual(self.kind(b"/FT /Tx"), "text")
        self.assertEqual(self.kind(b"/FT /Btn"), "checkbox")
        self.assertEqual(self.kind(b"/FT /Btn", RADIO), "radio")
        self.assertEqual(self.kind(b"/FT /Btn", PUSHBUTTON), "pushbutton")
        self.assertEqual(self.kind(b"/FT /Btn", PUSHBUTTON | RADIO), "pushbutton")
        self.assertEqual(self.kind(b"/FT /Ch"), "list")
        self.assertEqual(self.kind(b"/FT /Ch", COMBO), "combo")
        self.assertEqual(self.kind(b"/FT /Sig"), "signature")
        self.assertEqual(self.kind(b"/FT /Other"), "unknown")
        self.assertEqual(one(b"<< /T (f) >>").field_type, "unknown")
        self.assertIsNone(one(b"<< /T (f) /FT (Tx) >>").pdf_type)
        self.assertEqual(one(b"<< /T (f) /FT /Other >>").pdf_type, "Other")

    def test_flag_helpers_follow_the_field_type(self):
        text = one(b"<< /T (f) /FT /Tx /Ff %d >>" % (
            READ_ONLY | REQUIRED | NO_EXPORT | MULTILINE | PASSWORD | FILE_SELECT | NO_SPELL
            | NO_SCROLL | COMB | RICH))
        for flag in ("read_only", "required", "no_export", "multiline", "password", "file_select",
                     "do_not_spell_check", "do_not_scroll", "comb", "rich_text"):
            self.assertTrue(getattr(text, flag), flag)
        for flag in ("radio", "pushbutton", "combo", "edit", "multi_select", "no_toggle_to_off",
                     "radios_in_unison", "sort", "commit_on_selection_change"):
            self.assertFalse(getattr(text, flag), flag)
        button = one(b"<< /T (f) /FT /Btn /Ff %d >>" % (NO_TOGGLE | RADIO | RICH))
        self.assertTrue(button.no_toggle_to_off and button.radio and button.radios_in_unison)
        self.assertFalse(button.rich_text)    # the same bit means something else on a text field
        choice = one(b"<< /T (f) /FT /Ch /Ff %d >>" % (COMBO | EDIT | SORT | MULTI_SELECT | COMMIT | NO_SPELL))
        for flag in ("combo", "edit", "sort", "multi_select", "commit_on_selection_change",
                     "do_not_spell_check"):
            self.assertTrue(getattr(choice, flag), flag)
        self.assertFalse(choice.multiline)
        self.assertTrue(one(b"<< /T (f) /FT /Sig /Ff 1 >>").read_only)
        self.assertEqual(one(b"<< /T (f) /FT /Sig /Ff 3 >>").flags, 3)

    def test_wrong_typed_flags(self):
        for body in (b"/Ff (x)", b"/Ff 1.5", b"/Ff true", b"/Ff [1]", b"/Ff << >>"):
            self.assertEqual(one(b"<< /T (f) /FT /Tx %s >>" % body).flags, 0, body)
        self.assertEqual(one(b"<< /T (f) /FT /Tx /Ff -1 >>").flags, 0xFFFFFFFF)


class ValueTests(unittest.TestCase):

    def test_text_encodings(self):
        self.assertEqual(one(b"<< /T (f) /FT /Tx /V (plain) >>").value, "plain")
        self.assertEqual(one(b"<< /T (f) /FT /Tx /V (caf\\351) >>").value, "café")   # PDFDocEncoding
        self.assertEqual(one(b"<< /T (f) /FT /Tx /V (\\200 \\240) >>").value, "• €")
        self.assertEqual(one(b"<< /T (f) /FT /Tx /V <FEFF041F04400438> >>").value, "При")
        self.assertEqual(one(b"<< /T (f) /FT /Tx /V <FFFE4100> >>").value, "A")
        self.assertEqual(one(b"<< /T (f) /FT /Tx /V <FEFF00480069D83DDE00021> >>").value[:2], "Hi")
        self.assertEqual(one(b"<< /T (f) /FT /Tx /DV <FEFF00DF> >>").default_value, "ß")
        self.assertEqual(one(b"<< /T (f) /FT /Tx /V () >>").value, "")

    def test_wrong_typed_values(self):
        for body in (b"/V 5", b"/V 1.5", b"/V true", b"/V << /A 1 >>", b"/V null", b"/DV 5"):
            field = one(b"<< /T (f) /FT /Tx %s >>" % body)
            self.assertIsNone(field.value, body)
            self.assertIsNone(field.default_value, body)

    def test_a_stream_value_is_not_reported(self):
        data = form_file({
            10: b"<< /T (f) /FT /Tx /V 11 0 R >>",
            11: b"<< /Length 3 >>\nstream\nabc\nendstream",
        })
        self.assertIsNone(fields_of(data)[0].value)

    def test_check_box_states(self):
        ap = b"/Rect [0 0 1 1] /AP << /N << /Yes 90 0 R /Off 91 0 R >> >>"
        cases = [
            (b"/V /Yes /AS /Yes", "Yes", True),
            (b"/V /Off /AS /Yes", "Off", False),
            (b"/V /Yes /AS /Off", "Yes", True),
            (b"/AS /Yes", None, True),
            (b"/AS /Off", None, False),
            (b"", None, False),
            (b"/V (Yes)", "Yes", True),
            (b"/V (Off)", "Off", False),
            (b"/V 5", None, False),
            (b"/V [/Yes]", ("Yes",), False),
        ]
        for body, value, checked in cases:
            field = one(b"<< /T (f) /FT /Btn %s %s >>" % (body, ap))
            self.assertEqual(field.value, value, body)
            self.assertIs(field.checked, checked, body)
            self.assertEqual(field.export_values, ("Yes",))
        self.assertIsNone(one(b"<< /T (f) /FT /Tx /V /Yes >>").checked)
        self.assertIsNone(one(b"<< /T (f) /FT /Btn /Ff 65536 /V /Yes >>").checked)

    def test_on_state_comes_from_the_normal_then_the_down_appearance(self):
        field = one(b"<< /T (f) /FT /Btn /Rect [0 0 1 1] /AP << /N << /Off 90 0 R >> /D << /Off 90 0 R /On 91 0 R >> >> >>")
        self.assertEqual(field.widgets[0].on_state, "On")
        self.assertEqual(field.widgets[0].appearance_states, ("Off",))
        stream_normal = one(b"<< /T (f) /FT /Btn /Rect [0 0 1 1] /AP << /N 90 0 R >> >>")
        self.assertEqual((stream_normal.widgets[0].on_state, stream_normal.widgets[0].appearance_states),
                         (None, ()))
        for ap in (b"/AP 5", b"/AP [1]", b"/AP << /N 5 >>"):
            widget = one(b"<< /T (f) /FT /Btn /Rect [0 0 1 1] %s >>" % ap).widgets[0]
            self.assertEqual((widget.on_state, widget.appearance_states), (None, ()))

    def test_choice_selection(self):
        self.assertEqual(one(b"<< /T (f) /FT /Ch /V (a) >>").selected_values, ("a",))
        self.assertEqual(one(b"<< /T (f) /FT /Ch /V [(a) (b) 5] >>").value, ("a", "b"))
        self.assertEqual(one(b"<< /T (f) /FT /Ch /V [] >>").selected_values, ())
        self.assertEqual(one(b"<< /T (f) /FT /Ch >>").selected_values, ())
        self.assertEqual(one(b"<< /T (f) /FT /Tx /V (a) >>").selected_values, ())

    def test_options(self):
        field = one(b"<< /T (f) /FT /Ch /Opt [(one) [(2) (Two)] <FEFF00DF> [(only)] [5 6] [(x) 7] 9 "
                    b"[<FEFF00E9> (caf\\351)]] >>")
        self.assertEqual(list(field.options), [
            FormOption("one", "one"), FormOption("2", "Two"), FormOption("ß", "ß"),
            FormOption("x", "x"), FormOption("é", "café")])
        for body in (b"/Opt (x)", b"/Opt 5", b"/Opt << >>", b"/Opt null"):
            self.assertEqual(one(b"<< /T (f) /FT /Ch %s >>" % body).options, (), body)
        self.assertEqual(one(b"<< /T (f) /FT /Tx /Opt [(a)] >>").options, ())

    def test_option_array_is_bounded(self):
        from . import forms
        old = forms._MAX_OPTIONS
        forms._MAX_OPTIONS = 3
        try:
            field = one(b"<< /T (f) /FT /Ch /Opt [(a) (b) (c) (d) (e)] >>")
        finally:
            forms._MAX_OPTIONS = old
        self.assertEqual([o.value for o in field.options], ["a", "b", "c"])

    def test_self_referencing_value_arrays_do_not_recurse(self):
        data = form_file({
            10: b"<< /T (f) /FT /Ch /V 20 0 R /DV 20 0 R /Opt 20 0 R /Rect 20 0 R >>",
            20: b"[20 0 R (a) 20 0 R]",
        })
        field = fields_of(data)[0]
        self.assertEqual((field.value, field.default_value), (("a",), ("a",)))
        self.assertEqual([o.value for o in field.options if o.value == "a"], ["a"] * len(field.options))
        self.assertEqual(field.widgets[0].rect, None)

    def test_shared_option_array_is_decoded_once(self):
        from . import forms
        extra = {20: b"[(a) (b)]"}
        extra.update((10 + n, b"<< /T (f%d) /FT /Ch /Opt 20 0 R >>" % n) for n in range(5))
        data = form_file(extra, fields=b"10 0 R 11 0 R 12 0 R 13 0 R 14 0 R")
        calls = []
        real = forms._options
        forms._options = lambda value: calls.append(1) or real(value)
        try:
            fields = fields_of(data)
        finally:
            forms._options = real
        self.assertEqual(len(calls), 1)
        self.assertEqual([len(f.options) for f in fields], [2] * 5)

    def test_text_attributes(self):
        field = one(b"<< /T (f) /FT /Tx /TU <FEFF0041> /TM (map\\351) /MaxLen 12 /Q 2 /DA (/F 9 Tf) >>")
        self.assertEqual((field.alternate_name, field.mapping_name), ("A", "mapé"))
        self.assertEqual((field.max_length, field.quadding, field.default_appearance), (12, 2, "/F 9 Tf"))
        bad = one(b"<< /T (f) /FT /Tx /TU 5 /TM [1] /MaxLen (9) /Q /Left /DA 7 >>")
        self.assertEqual((bad.alternate_name, bad.mapping_name, bad.max_length, bad.quadding,
                          bad.default_appearance), (None, None, None, None, None))
        self.assertIsNone(one(b"<< /T (f) /FT /Tx /MaxLen -3 >>").max_length)

    def test_attributes_that_are_not_inherited(self):
        data = form_file({
            10: b"<< /T (p) /TU (parent tip) /TM (parent map) /Kids [11 0 R] >>",
            11: b"<< /T (c) /FT /Tx >>",
        })
        field = fields_of(data)[0]
        self.assertEqual((field.alternate_name, field.mapping_name), (None, None))


class InheritanceTests(unittest.TestCase):

    def test_attributes_come_from_the_nearest_ancestor(self):
        data = form_file({
            10: b"<< /T (top) /FT /Tx /Ff 2 /V (top value) /DV (top default) /MaxLen 5 /Q 1 "
                b"/DA (top da) /Opt [(a)] /Kids [11 0 R 13 0 R] >>",
            11: b"<< /T (mid) /Ff 4 /V (mid value) /Parent 10 0 R /Kids [12 0 R] >>",
            12: b"<< /T (leaf) /Parent 11 0 R >>",
            13: b"<< /T (own) /FT /Ch /Ff 0 /V (own value) /Parent 10 0 R >>",
        })
        leaf, own = fields_of(data)
        self.assertEqual(leaf.name, "top.mid.leaf")
        self.assertEqual((leaf.pdf_type, leaf.flags, leaf.value, leaf.default_value),
                         ("Tx", 4, "mid value", "top default"))
        self.assertEqual((leaf.max_length, leaf.quadding, leaf.default_appearance), (5, 1, "top da"))
        self.assertEqual(own.name, "top.own")
        self.assertEqual((own.pdf_type, own.field_type, own.flags, own.value), ("Ch", "list", 0, "own value"))
        self.assertEqual([o.value for o in own.options], ["a"])

    def test_wrong_typed_inherited_type_is_skipped(self):
        data = form_file({
            10: b"<< /T (a) /FT /Tx /Kids [11 0 R] >>",
            11: b"<< /T (b) /FT (junk) /Kids [12 0 R] >>",
            12: b"<< /T (c) >>",
        })
        self.assertEqual(fields_of(data)[0].pdf_type, "Tx")

    def test_inheritance_follows_the_tree_not_parent_entries(self):
        data = form_file({
            10: b"<< /T (a) /FT /Tx /V (right) /Kids [11 0 R] >>",
            11: b"<< /T (b) /Parent 12 0 R >>",
            12: b"<< /T (z) /FT /Btn /V (wrong) >>",
        })
        field = fields_of(data)[0]
        self.assertEqual((field.name, field.pdf_type, field.value), ("a.b", "Tx", "right"))


class StructureTests(unittest.TestCase):

    def test_hierarchical_names(self):
        data = form_file({
            10: b"<< /T (form) /Kids [11 0 R 12 0 R 13 0 R 14 0 R] >>",
            11: b"<< /T (a.b) /FT /Tx >>",
            12: b"<< /FT /Tx /T () >>",
            13: b"<< /FT /Tx /Kids [15 0 R] >>",
            14: b"<< /FT /Tx /T <FEFF0414> >>",
            15: b"<< /T (deep) /FT /Tx >>",
        })
        fields = fields_of(data)
        self.assertEqual([f.name for f in fields], ["form.a.b", "form", "form.deep", "form.Д"])
        self.assertEqual([f.partial_name for f in fields], ["a.b", None, "deep", "Д"])

    def test_unnamed_field(self):
        field = one(b"<< /FT /Tx >>")
        self.assertEqual((field.name, field.partial_name), (None, None))
        self.assertIsNone(open_bytes(form_file({10: b"<< /FT /Tx >>"})).form.get(None))

    def test_non_terminal_nodes_are_not_fields(self):
        data = form_file({
            10: b"<< /T (g) /FT /Tx /Kids [11 0 R 12 0 R] >>",
            11: b"<< /T (one) >>",
            12: b"<< /T (two) /Kids [13 0 R] >>",
            13: b"<< /T (three) >>",
        })
        self.assertEqual([f.name for f in fields_of(data)], ["g.one", "g.two.three"])

    def test_merged_field_and_widget(self):
        field = one(b"<< /T (f) /FT /Tx /Subtype /Widget /Rect [10 20 30 40] /AS /X >>")
        self.assertEqual(len(field.widgets), 1)
        self.assertEqual(field.widgets[0].rect, (10.0, 20.0, 30.0, 40.0))
        self.assertEqual(field.widgets[0].appearance_state, "X")

    def test_field_without_a_widget(self):
        self.assertEqual(one(b"<< /T (f) /FT /Tx >>").widgets, ())
        self.assertEqual(one(b"<< /T (f) /FT /Tx /Kids [] >>").widgets, ())

    def test_widget_kids_without_names(self):
        data = form_file({
            10: b"<< /T (g) /FT /Btn /Ff 32768 /V /B /Kids [11 0 R 12 0 R 99 0 R 13 0 R] >>",
            11: b"<< /Subtype /Widget /Rect [30 40 10 20] /AS /A /AP << /N << /A 90 0 R /Off 91 0 R >> >> "
                b"/P 3 0 R /Parent 10 0 R >>",
            12: b"<< /Subtype /Widget /Rect [0 0 5 5] /AS /Off /AP << /N << /B 90 0 R /Off 91 0 R >> >> "
                b"/P 4 0 R /Parent 10 0 R >>",
            13: b"<< /Rect [0 0 1] /Parent 10 0 R >>",
        })
        field = fields_of(data)[0]
        self.assertEqual([w.rect for w in field.widgets], [(10.0, 20.0, 30.0, 40.0), (0.0, 0.0, 5.0, 5.0), None])
        self.assertEqual([w.page_number for w in field.widgets], [1, 2, None])
        self.assertEqual(field.export_values, ("A", "B"))
        self.assertEqual(field.value, "B")

    def test_cycle_in_kids(self):
        data = form_file({
            10: b"<< /T (a) /Kids [11 0 R 12 0 R] >>",
            11: b"<< /T (b) /Kids [10 0 R 11 0 R] >>",
            12: b"<< /T (c) /FT /Tx >>",
        }, fields=b"10 0 R 10 0 R")
        self.assertEqual([f.name for f in fields_of(data)], ["a.b", "a.c"])

    def test_a_field_listed_twice_is_reported_once(self):
        data = form_file({10: b"<< /T (a) /FT /Tx >>"}, fields=b"10 0 R 10 0 R 10 0 R")
        self.assertEqual(len(fields_of(data)), 1)

    def test_deep_tree_is_cut_off(self):
        extra = dict((10 + n, b"<< /T (n) /Kids [%d 0 R] >>" % (11 + n)) for n in range(80))
        extra[90] = b"<< /T (leaf) /FT /Tx >>"
        form = open_bytes(form_file(extra)).form
        self.assertEqual(form.fields, ())
        self.assertTrue(form.truncated)

    def test_depth_just_inside_the_limit(self):
        extra = dict((10 + n, b"<< /T (n) /Kids [%d 0 R] >>" % (11 + n)) for n in range(60))
        extra[70] = b"<< /T (leaf) /FT /Tx >>"
        form = open_bytes(form_file(extra)).form
        self.assertEqual(len(form.fields), 1)
        self.assertTrue(form.fields[0].name.endswith(".leaf"))
        self.assertFalse(form.truncated)

    def test_wide_tree_hits_the_node_limit(self):
        from . import signatures
        extra = dict((10 + n, b"<< /T (n%d) /FT /Tx >>" % n) for n in range(30))
        refs = b" ".join(b"%d 0 R" % number for number in sorted(extra))
        data = form_file(extra, fields=refs)
        old = signatures._MAX_FIELD_NODES
        signatures._MAX_FIELD_NODES = 10
        try:
            with self.assertLogs("pdfreader.signatures", "WARNING"):
                form = open_bytes(data).form
        finally:
            signatures._MAX_FIELD_NODES = old
        self.assertTrue(form.truncated)
        self.assertEqual(len(form.fields), 10)

        # a parent whose kids were not all visited is not reported as a field
        tree = dict(extra)
        tree[40] = b"<< /T (g) /Kids [%s] >>" % refs
        signatures._MAX_FIELD_NODES = 10
        try:
            with self.assertLogs("pdfreader.signatures", "WARNING"):
                form = open_bytes(form_file(tree, fields=b"40 0 R")).form
        finally:
            signatures._MAX_FIELD_NODES = old
        self.assertTrue(form.truncated)
        self.assertEqual(len(form.fields), 9)
        self.assertTrue(all(f.name.startswith("g.n") for f in form.fields))

    def test_a_damaged_field_object_is_skipped(self):
        data = form_file({10: b"<< /T (broken) /V <<<< >>", 11: b"<< /T (ok) /FT /Tx >>"},
                         fields=b"10 0 R 11 0 R")
        self.assertEqual([f.name for f in fields_of(data)], ["ok"])

    def test_entries_that_are_not_dictionaries(self):
        data = form_file({10: b"<< /T (ok) /FT /Tx >>"}, fields=b"5 12 0 R (x) [1] null 10 0 R")
        self.assertEqual([f.name for f in fields_of(data)], ["ok"])

    def test_wrong_typed_kids(self):
        for kids in (b"5", b"(x)", b"<< >>", b"null"):
            field = one(b"<< /T (a) /FT /Tx /Rect [0 0 1 1] /Kids %s >>" % kids)
            self.assertEqual(field.name, "a", kids)
            self.assertEqual(len(field.widgets), 1, kids)


class FormLevelTests(unittest.TestCase):

    def test_no_acroform(self):
        data = form_file({}, acro=b"")
        document = open_bytes(data)
        self.assertIsNone(document.form)
        self.assertEqual(document.form_fields, [])

    def test_acroform_of_the_wrong_type(self):
        for acro in (b"/AcroForm 5", b"/AcroForm [1]", b"/AcroForm (x)", b"/AcroForm null",
                     b"/AcroForm 99 0 R"):
            document = open_bytes(form_file({}, acro=acro))
            self.assertIsNone(document.form, acro)
            self.assertEqual(document.form_fields, [], acro)

    def test_missing_or_wrong_typed_fields(self):
        for acro in (b"/AcroForm << >>", b"/AcroForm << /Fields 5 >>", b"/AcroForm << /Fields << >> >>",
                     b"/AcroForm << /Fields [] >>"):
            form = open_bytes(form_file({}, acro=acro)).form
            self.assertIsInstance(form, AcroForm, acro)
            self.assertEqual(form.fields, (), acro)

    def test_flags_and_defaults(self):
        form = open_bytes(form_file({}, acro=(
            b"/AcroForm << /Fields [] /NeedAppearances true /SigFlags 3 /DA (/Helv 0 Tf) /Q 2 /XFA [(a) 5 0 R] >>"
        ))).form
        self.assertTrue(form.need_appearances)
        self.assertTrue(form.has_xfa)
        self.assertEqual((form.signature_flags, form.default_appearance, form.quadding), (3, "/Helv 0 Tf", 2))
        plain = open_bytes(form_file({}, acro=b"/AcroForm << /Fields [] >>")).form
        self.assertFalse(plain.need_appearances or plain.has_xfa)
        self.assertEqual((plain.signature_flags, plain.default_appearance, plain.quadding), (0, None, None))

    def test_wrong_typed_form_entries(self):
        form = open_bytes(form_file({}, acro=(
            b"/AcroForm << /Fields [] /NeedAppearances (true) /SigFlags /x /DA 5 /Q (1) /XFA null >>"
        ))).form
        self.assertFalse(form.need_appearances or form.has_xfa)
        self.assertEqual((form.signature_flags, form.default_appearance, form.quadding), (0, None, None))

    def test_xfa_as_a_stream_is_only_reported(self):
        data = form_file({10: b"<< /T (f) /FT /Tx /V (stored) >>", 11: b"<< /Length 5 >>\nstream\n<xfa>\nendstream"},
                         acro=b"/AcroForm << /Fields [10 0 R] /XFA 11 0 R >>")
        form = open_bytes(data).form
        self.assertTrue(form.has_xfa)
        self.assertEqual(form.fields[0].value, "stored")

    def test_lookup_helpers(self):
        data = form_file({10: b"<< /T (a) /FT /Tx >>", 11: b"<< /T (a) /FT /Btn >>", 12: b"<< /T (b) /FT /Tx >>"},
                         fields=b"10 0 R 11 0 R 12 0 R")
        form = open_bytes(data).form
        self.assertEqual(len(form), 3)
        self.assertEqual(form.get("a").field_type, "text")       # the first of equal names
        self.assertEqual(form.get("b").name, "b")
        self.assertIsNone(form.get("missing"))
        self.assertEqual(form.get("missing", 1), 1)
        self.assertEqual([f.name for f in form], ["a", "a", "b"])

    def test_objects_are_read_only_and_comparable(self):
        field = one(b"<< /T (f) /FT /Tx /V (x) >>")
        with self.assertRaises(AttributeError):
            field.value = "y"
        with self.assertRaises(AttributeError):
            del field.value
        self.assertEqual(field, one(b"<< /T (f) /FT /Tx /V (x) >>"))
        self.assertNotEqual(field, one(b"<< /T (f) /FT /Tx /V (y) >>"))
        self.assertNotEqual(field, "f")
        self.assertEqual(len(set([field, one(b"<< /T (f) /FT /Tx /V (x) >>")])), 1)
        self.assertIn("name='f'", repr(field))
        self.assertIsInstance(field, FormField)
        form = open_bytes(form_file({10: b"<< /T (f) /FT /Tx >>"})).form
        with self.assertRaises(AttributeError):
            form.has_xfa = True
        self.assertIn("fields=1", repr(form))


class PageAssociationTests(unittest.TestCase):

    def test_page_entry(self):
        data = form_file({
            10: b"<< /T (a) /FT /Tx /Rect [0 0 1 1] /P 4 0 R >>",
            11: b"<< /T (b) /FT /Tx /Rect [0 0 1 1] /P 3 0 R >>",
        }, fields=b"10 0 R 11 0 R")
        self.assertEqual([f.widgets[0].page_number for f in fields_of(data)], [2, 1])

    def test_page_found_through_annotations_when_p_is_missing_or_stale(self):
        data = form_file({
            10: b"<< /T (a) /FT /Tx /Rect [0 0 1 1] >>",
            11: b"<< /T (b) /FT /Tx /Rect [0 0 1 1] /P 3 0 R >>",
            12: b"<< /T (c) /FT /Tx /Rect [0 0 1 1] /P 99 0 R >>",
            13: b"<< /T (d) /FT /Tx /Rect [0 0 1 1] /P 5 >>",
            14: b"<< /T (e) /FT /Tx /Rect [0 0 1 1] >>",
        }, fields=b"10 0 R 11 0 R 12 0 R 13 0 R 14 0 R", annots=(b"11 0 R 13 0 R", b"10 0 R 12 0 R"))
        self.assertEqual([f.widgets[0].page_number for f in fields_of(data)], [2, 1, 2, 1, None])

    def test_annotation_on_two_pages_gets_the_first(self):
        data = form_file({10: b"<< /T (a) /FT /Tx /Rect [0 0 1 1] >>"}, annots=(b"10 0 R", b"10 0 R"))
        self.assertEqual(fields_of(data)[0].widgets[0].page_number, 1)

    def test_widgets_of_one_field_on_several_pages(self):
        data = form_file({
            10: b"<< /T (a) /FT /Tx /Kids [11 0 R 12 0 R] >>",
            11: b"<< /Rect [0 0 1 1] /Parent 10 0 R >>",
            12: b"<< /Rect [0 0 1 1] /Parent 10 0 R >>",
        }, annots=(b"11 0 R", b"12 0 R"))
        form = open_bytes(data).form
        self.assertEqual([w.page_number for w in form.fields[0].widgets], [1, 2])
        self.assertEqual(len(form.fields_on_page(1)), 1)
        self.assertEqual(len(form.fields_on_page(2)), 1)

    def test_rect_forms(self):
        cases = [
            (b"[10 20 30 40]", (10.0, 20.0, 30.0, 40.0)),
            (b"[30 40 10 20]", (10.0, 20.0, 30.0, 40.0)),
            (b"[1.5 -2 3.25 4]", (1.5, -2.0, 3.25, 4.0)),
            (b"[1 2 3]", None), (b"[1 2 3 4 5]", None), (b"[1 2 3 (x)]", None),
            (b"[1 2 3 true]", None), (b"5", None), (b"(x)", None),
        ]
        for rect, expected in cases:
            field = one(b"<< /T (f) /FT /Tx /Subtype /Widget /Rect %s >>" % rect)
            self.assertEqual(field.widgets[0].rect, expected, rect)

    def test_page_found_after_the_caller_read_annotations(self):
        data = form_file({10: b"<< /T (a) /FT /Tx /Rect [0 0 1 1] >>"}, annots=(b"10 0 R", b""))
        document = open_bytes(data)
        document.page(1).Annots[0]
        self.assertEqual(document.form_fields[0].widgets[0].page_number, 1)

    def test_rect_too_large_for_a_float(self):
        field = one(b"<< /T (a) /FT /Tx /Rect [0 0 1 1" + b"0" * 400 + b"] >>")
        self.assertIsNone(field.widgets[0].rect)

    def test_empty_kids_at_the_depth_limit_is_not_a_truncation(self):
        extra = dict((10 + n, b"<< /T (n) /Kids [%d 0 R] >>" % (11 + n)) for n in range(64))
        extra[74] = b"<< /T (leaf) /FT /Tx /Kids [] >>"
        self.assertFalse(open_bytes(form_file(extra)).form.truncated)

    def test_damaged_page_tree_still_lists_fields(self):
        data = form_file({10: b"<< /T (a) /FT /Tx /Rect [0 0 1 1] /P 3 0 R >>"})
        data = data.replace(b"/Kids [3 0 R 4 0 R]", b"/Kids 5")
        with self.assertLogs("pdfreader.forms", "WARNING"):
            fields = fields_of(data)
        self.assertEqual(fields[0].name, "a")
        self.assertIsNone(fields[0].widgets[0].page_number)

    def test_annotation_index_is_bounded(self):
        from . import forms
        data = form_file({10: b"<< /T (a) /FT /Tx /Rect [0 0 1 1] >>"}, annots=(b"10 0 R 10 0 R", b""))
        old = forms._MAX_ANNOTATION_ENTRIES
        forms._MAX_ANNOTATION_ENTRIES = 1
        try:
            with self.assertLogs("pdfreader.forms", "WARNING"):
                fields = fields_of(data)
        finally:
            forms._MAX_ANNOTATION_ENTRIES = old
        self.assertEqual(fields[0].widgets[0].page_number, 1)

    def test_pages_are_not_read_without_widgets(self):
        data = form_file({10: b"<< /T (a) /FT /Tx >>"}).replace(b"/Kids [3 0 R 4 0 R]", b"/Kids 5")
        self.assertEqual(fields_of(data)[0].name, "a")


class EncryptedTests(unittest.TestCase):
    """Strings of field dictionaries are decrypted before they are decoded."""

    USER = prepare("user-word")
    OWNER = prepare("owner-word")

    def build(self):
        encrypt = encrypt_dictionary_text(make_encryption_values(self.USER, self.OWNER)).encode("ascii")

        def secret(number, text):
            return b"<" + encrypt_data(number, text).hex().encode("ascii") + b">"

        objects = {
            1: b"<< /Type /Catalog /Pages 2 0 R /AcroForm << /Fields [4 0 R 5 0 R] >> >>",
            2: b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            3: b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 100 100] /Annots [4 0 R] >>",
            4: b"<< /FT /Tx /T " + secret(4, b"city") + b" /V " + secret(4, "Zürich".encode("latin-1")) +
               b" /TU " + secret(4, b"Tip") + b" /Rect [0 0 5 5] >>",
            5: b"<< /FT /Ch /T " + secret(5, b"area") + b" /V " + secret(5, b"b") +
               b" /Opt [" + secret(5, b"a") + b" [" + secret(5, b"b") + b" " + secret(5, b"Bee") + b"]] >>",
            6: encrypt,
        }
        file_id = FILE_ID.hex().encode("ascii")
        return assemble(objects, trailer_extra=b"/Encrypt 6 0 R /ID [<%s> <%s>]" % (file_id, file_id),
                        header=b"%PDF-2.0\n")

    def test_encrypted_document(self):
        for password in ("user-word", "owner-word"):
            city, area = fields_of(self.build(), password=password)
            self.assertEqual((city.name, city.value, city.alternate_name), ("city", "Zürich", "Tip"))
            self.assertEqual(city.widgets[0].page_number, 1)
            self.assertEqual((area.name, area.value), ("area", "b"))
            self.assertEqual(list(area.options), [FormOption("a", "a"), FormOption("b", "Bee")])


class QuietTests(unittest.TestCase):

    def test_logging_is_quiet_for_a_normal_file(self):
        records = []

        class Collect(logging.Handler):
            def emit(self, record):
                records.append(record)

        handler = Collect()
        loggers = [logging.getLogger(name) for name in ("pdfreader.forms", "pdfreader.signatures")]
        for logger in loggers:
            logger.addHandler(handler)
        try:
            with open(SAMPLE, "rb") as stream:
                self.assertEqual(len(PDFDocument(stream).form_fields), 11)
        finally:
            for logger in loggers:
                logger.removeHandler(handler)
        self.assertEqual(records, [])


class RaisingDict(dict):
    """A dictionary whose reads hit a safety limit."""

    def get(self, key, default=None):
        raise ParserLimitError("limit")


class ReachedLimitTests(unittest.TestCase):
    """A safety limit that trips while the form is read must not look like a damaged form."""

    WIDGET = (b"<< /Type /Annot /Subtype /Widget /FT /Tx /T (a) /Rect [0 0 10 10] >>")

    def test_an_entry_read_that_hits_a_limit_is_raised(self):
        with self.assertRaises(ParserLimitError):
            forms._entry(RaisingDict(), "Fields")

    def test_the_form_lookup_raises_a_reached_limit(self):
        with self.assertRaises(ParserLimitError):
            forms._find_form(types.SimpleNamespace(root=RaisingDict()))

    def test_the_annotation_read_raises_a_reached_limit(self):
        data = form_file({10: self.WIDGET}, annots=(b"10 0 R", b""))
        document = open_bytes(data)

        def pages(number):
            # two readable pages, then the end of the document: a regression fails, never loops
            if number >= 2:
                raise IndexError(number)
            return RaisingDict()

        with mock.patch.object(PDFDocument, "page", side_effect=pages):
            with self.assertRaises(ParserLimitError):
                document.form_fields

    def test_building_a_field_raises_a_reached_limit(self):
        document = open_bytes(form_file({10: self.WIDGET}, annots=(b"10 0 R", b"")))
        with mock.patch.object(forms, "_build_field", side_effect=ParserLimitError("limit")):
            with self.assertRaises(ParserLimitError):
                document.form_fields

    def test_the_page_tree_walk_raises_a_reached_limit(self):
        widget = b"<< /Type /Annot /Subtype /Widget /FT /Tx /T (a) /P 3 0 R /Rect [0 0 10 10] >>"
        data = form_file({10: widget}, annots=(b"10 0 R", b""))
        document = open_bytes(data)
        with mock.patch.object(PDFDocument, "pages", side_effect=ParserLimitError("limit")):
            with self.assertRaises(ParserLimitError):
                document.form_fields

    def test_the_widget_search_raises_a_reached_limit(self):
        data = form_file({10: self.WIDGET}, annots=(b"10 0 R", b""))
        document = open_bytes(data)
        with mock.patch.object(PDFDocument, "page", side_effect=ParserLimitError("limit")):
            with self.assertRaises(ParserLimitError):
                document.form_fields

    def test_a_damaged_form_is_still_partial_not_raised(self):
        data = form_file({10: self.WIDGET}, annots=(b"10 0 R", b""))
        document = open_bytes(data)
        with mock.patch.object(PDFDocument, "page", side_effect=NavigationException("damaged")):
            self.assertEqual(1, len(document.form_fields))


if __name__ == "__main__":
    unittest.main()
