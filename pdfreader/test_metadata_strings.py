"""PDF text-string decoding and date parsing for the /Info dictionary."""
import datetime
import io
import json
import random
import sys
import unittest
from io import StringIO
from unittest.mock import patch

from dateutil import tz

from . import PDFDocument, cli
from .test_malformed_structure import pdf_with
from .utils import decode_pdf_text_string, from_pdf_datetime


def info_of(body):
    data = pdf_with(info={5: body}, trailer_extra=b"/Info 5 0 R")
    return PDFDocument(io.BytesIO(data)).metadata


class DecodeTextStringTest(unittest.TestCase):

    def test_ascii_and_utf8_are_unchanged(self):
        self.assertEqual("Hello", decode_pdf_text_string(b"Hello"))
        self.assertEqual("", decode_pdf_text_string(b""))
        self.assertEqual(
            "caf\u00e9 \u0416", decode_pdf_text_string("caf\u00e9 \u0416".encode("utf-8"))
        )

    def test_utf16_with_byte_order_mark(self):
        text = "Caf\u00e9 \u0416 \U0001f600"
        self.assertEqual(
            text, decode_pdf_text_string(b"\xfe\xff" + text.encode("utf-16-be"))
        )
        self.assertEqual(
            text, decode_pdf_text_string(b"\xff\xfe" + text.encode("utf-16-le"))
        )

    def test_utf8_with_byte_order_mark_drops_the_mark(self):
        self.assertEqual(
            "Caf\u00e9", decode_pdf_text_string(b"\xef\xbb\xbfCaf\xc3\xa9")
        )

    def test_pdfdoc_encoding(self):
        self.assertEqual("caf\u00e9", decode_pdf_text_string(b"caf\xe9"))
        # the euro sign and the bullet differ from Latin-1
        self.assertEqual("\u20ac \u2022", decode_pdf_text_string(b"\xa0 \x80"))

    def test_hex_strings(self):
        self.assertEqual("Hello", decode_pdf_text_string("48656C6C6F"))
        self.assertEqual("\u0416!", decode_pdf_text_string("FEFF04160021"))
        self.assertEqual("Hello", decode_pdf_text_string("48 65 6c 6C\n6F"))
        # a final missing digit counts as 0 (ISO 32000-1, 7.3.4.3)
        self.assertEqual("@", decode_pdf_text_string("4"))
        self.assertEqual("", decode_pdf_text_string(""))
        self.assertEqual("zz", decode_pdf_text_string("zz"))

    def test_language_escape_sequences_are_removed(self):
        raw = "\x1ben\x1bHello \x1bde-CH\x1bWelt".encode("utf-16-be")
        self.assertEqual(
            "Hello Welt", decode_pdf_text_string(b"\xfe\xff" + raw)
        )
        self.assertEqual(
            "Hello", decode_pdf_text_string(b"\xef\xbb\xbf\x1ben\x1bHello")
        )

    def test_lone_surrogates_and_bad_bytes_never_raise(self):
        self.assertEqual("\ufffd", decode_pdf_text_string(b"\xfe\xff\xd8\x00"))
        self.assertEqual("\ufffd", decode_pdf_text_string(b"\xfe\xff\xdc\x00"))
        self.assertEqual(
            "A\ufffd", decode_pdf_text_string(b"\xfe\xff\x00A\x00")
        )
        self.assertEqual(
            "\ufffd", decode_pdf_text_string(b"\xef\xbb\xbf\xff")
        )
        self.assertEqual("", decode_pdf_text_string(b"\xfe\xff"))
        rng = random.Random(7)
        samples = [bytes([value]) for value in range(256)]
        for prefix in (b"", b"\xfe\xff", b"\xff\xfe", b"\xef\xbb\xbf"):
            samples.extend(
                prefix + bytes(rng.randrange(256) for _ in range(rng.randrange(12)))
                for _ in range(400)
            )
        for sample in samples:
            text = decode_pdf_text_string(sample)
            self.assertIsInstance(text, str)
            text.encode("utf-8")  # no lone surrogates


class MetadataStringsTest(unittest.TestCase):

    def test_hex_and_utf16_strings_become_text(self):
        info = info_of(
            b"<< /Author <48656C6C6F> /Title <FEFF041600210> "
            b"/Subject (\xfe\xff\x04\x16\x00!) /Creator (\xef\xbb\xbfCaf\xc3\xa9) "
            b"/Producer (caf\xe9) /Keywords (plain) >>"
        )
        self.assertEqual(
            {
                "Author": "Hello",
                "Title": "\u0416!\ufffd",
                "Subject": "\u0416!",
                "Creator": "Caf\u00e9",
                "Producer": "caf\u00e9",
                "Keywords": "plain",
            },
            info,
        )

    def test_values_are_never_bytes_and_never_contain_surrogates(self):
        info = info_of(
            b"<< /A (\xfe\xff\xd8\x00) /B <FEFFDC00> /C (\xff\xfe\x00\xd8) >>"
        )
        for value in info.values():
            self.assertIsInstance(value, str)
            value.encode("utf-8")

    def test_json_report_has_readable_text(self):
        data = pdf_with(
            info={5: b"<< /Title (\xfe\xff\x04\x16\x00!) /Author <48656C6C6F> >>"},
            trailer_extra=b"/Info 5 0 R",
        )
        status, output, error = run_cli(data)
        self.assertEqual(0, status, error)
        metadata = json.loads(output)["document"]["metadata"]
        self.assertEqual({"Title": "\u0416!", "Author": "Hello"}, metadata)


class DateTest(unittest.TestCase):

    def test_existing_results_are_unchanged(self):
        self.assertEqual(
            datetime.datetime(2021, 2, 12, 1, 42, 4, tzinfo=tz.tzutc()),
            from_pdf_datetime("D:20210212014204Z00'00'"),
        )
        value = from_pdf_datetime("D:20210212014204+05'30'")
        self.assertEqual(datetime.timedelta(hours=5, minutes=30), value.utcoffset())
        value = from_pdf_datetime("D:20210212014204-08'00'")
        self.assertEqual(datetime.timedelta(hours=-8), value.utcoffset())
        self.assertEqual("2021-02-12T01:42:04-08:00", value.isoformat())

    def test_short_forms_are_accepted(self):
        utc = tz.tzutc()
        cases = {
            "D:2021": datetime.datetime(2021, 1, 1),
            "D:202102": datetime.datetime(2021, 2, 1),
            "D:20210212": datetime.datetime(2021, 2, 12),
            "D:2021021201": datetime.datetime(2021, 2, 12, 1),
            "D:202102120142": datetime.datetime(2021, 2, 12, 1, 42),
            "D:20210212014204": datetime.datetime(2021, 2, 12, 1, 42, 4),
            "D:20210212014204Z": datetime.datetime(2021, 2, 12, 1, 42, 4, tzinfo=utc),
            "D:20210212014204Z00": datetime.datetime(2021, 2, 12, 1, 42, 4, tzinfo=utc),
            "D:20210212014204Z00'00": datetime.datetime(2021, 2, 12, 1, 42, 4, tzinfo=utc),
            "D:2021Z": datetime.datetime(2021, 1, 1, tzinfo=utc),
        }
        for text, expected in cases.items():
            with self.subTest(text):
                value = from_pdf_datetime(text)
                self.assertEqual(expected, value)
                self.assertEqual(expected.tzinfo is None, value.tzinfo is None)
        for text in ("D:20210212014204+01'00", "D:20210212014204+01",
                     "D:20210212014204+01'", "D:20210212014204+0100"):
            with self.subTest(text):
                self.assertEqual(
                    datetime.timedelta(hours=1),
                    from_pdf_datetime(text).utcoffset(),
                )

    def test_invalid_dates_raise_value_error(self):
        for text in (
            "", "D:", "D:21", "D:202", "D:20211312", "D:20210230",
            "D:2021021224", "D:202102120160", "D:20210212014260",
            "D:20210212014204+25'00'", "D:20210212014204-99'00'",
            "D:20210212014204+24'00'", "D:20210212014204+01'60'",
            "D:20210212014204z", "D:20210212014204z00'00'",
            "D:20210212014204?01'00'", "D:20210212014204+", "D:20210212014204 ",
            "20210212014204", "D:2021021201420", "D:\u0662021",
            "D:20210212014204+01'00'x", "D:2021\n",
        ):
            with self.subTest(text):
                with self.assertRaises(ValueError):
                    from_pdf_datetime(text)
        with self.assertRaises(ValueError):
            from_pdf_datetime(None)

    def test_metadata_leaves_unusable_dates_as_strings(self):
        info = info_of(
            b"<< /CreationDate (D:20210212014204+25'00') "
            b"/ModDate (D:20210212014204z) >>"
        )
        self.assertEqual("D:20210212014204+25'00'", info["CreationDate"])
        self.assertEqual("D:20210212014204z", info["ModDate"])

    def test_metadata_parses_short_and_hex_dates(self):
        info = info_of(b"<< /CreationDate (D:2021) /ModDate <443A32303231303231323031343230345A> >>")
        self.assertEqual(datetime.datetime(2021, 1, 1), info["CreationDate"])
        self.assertEqual(
            datetime.datetime(2021, 2, 12, 1, 42, 4, tzinfo=tz.tzutc()),
            info["ModDate"],
        )

    def test_json_report_survives_extreme_offsets(self):
        data = pdf_with(
            info={5: b"<< /CreationDate (D:20210212014204+25'00') >>"},
            trailer_extra=b"/Info 5 0 R",
        )
        status, output, error = run_cli(data)
        self.assertEqual(0, status, error)
        self.assertEqual(
            "D:20210212014204+25'00'",
            json.loads(output)["document"]["metadata"]["CreationDate"],
        )


def run_cli(data):
    stdout, stderr = StringIO(), StringIO()

    class Stdin(object):
        buffer = io.BytesIO(data)

        def fileno(self):
            raise io.UnsupportedOperation("fileno")

    with patch.object(sys, "stdin", Stdin()), \
            patch.object(sys, "stdout", stdout), \
            patch.object(sys, "stderr", stderr):
        status = cli.main(["--json", "-"])
    return status, stdout.getvalue(), stderr.getvalue()


if __name__ == "__main__":
    unittest.main()
