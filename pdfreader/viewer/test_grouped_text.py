import unittest
from decimal import Decimal

from pdfreader.types.content import Operator
from pdfreader.types.native import HexString, String
from pdfreader.viewer.canvas import SimpleCanvas
from pdfreader.viewer.simple import TextOperatorsMixin


class TextHandler(TextOperatorsMixin):

    def __init__(self):
        self.canvas = SimpleCanvas()

    def decode_string(self, value):
        if isinstance(value, HexString):
            return value.to_string()
        return value.decode("ascii")


class GroupedTextTestCase(unittest.TestCase):

    def setUp(self):
        self.handler = TextHandler()

    def test_tj_preserves_fragments_and_adds_grouped_text(self):
        operands = [
            String(b"Pr"),
            Decimal("-800"),
            HexString("6f6772"),
            Decimal("120"),
            String(b"ess Report"),
        ]
        operator = Operator("TJ", [operands])

        self.handler.on_TJ(operator)

        self.assertEqual(
            self.handler.canvas.strings,
            ["Pr", "ogr", "ess Report"],
        )
        self.assertEqual(
            self.handler.canvas.grouped_strings,
            ["Progress Report"],
        )
        self.assertEqual(
            operator.args[0],
            ["(Pr)", Decimal("-800"), "(ogr)", Decimal("120"), "(ess Report)"],
        )

    def test_tj_positioning_never_creates_spaces(self):
        operator = Operator(
            "TJ",
            [[String(b"A"), Decimal("-1000"), String(b"B"), Decimal("1000"), String(b"C")]],
        )

        self.handler.on_TJ(operator)

        self.assertEqual(self.handler.canvas.grouped_strings, ["ABC"])

    def test_numeric_only_tj_does_not_add_empty_group(self):
        operator = Operator("TJ", [[Decimal("-1000"), Decimal("1000")]])

        self.handler.on_TJ(operator)

        self.assertEqual(self.handler.canvas.strings, [])
        self.assertEqual(self.handler.canvas.grouped_strings, [])

    def test_single_string_operator_adds_both_views(self):
        operator = Operator("Tj", [String(b"Progress Report")])

        self.handler.on_Tj(operator)

        self.assertEqual(self.handler.canvas.strings, ["Progress Report"])
        self.assertEqual(self.handler.canvas.grouped_strings, ["Progress Report"])
        self.assertEqual(operator.args, ["(Progress Report)"])


if __name__ == "__main__":
    unittest.main()
