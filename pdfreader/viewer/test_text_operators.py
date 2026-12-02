import unittest

from .simple import TextOperatorsMixin
from ..types.content import Operator


class TextOperatorsRegressionTest(unittest.TestCase):

    def setUp(self):
        self.viewer = TextOperatorsMixin()
        self.viewer.bracket_commands_stack = []

    def test_recovers_from_nested_bt_and_unmatched_et(self):
        bt = Operator('BT', [])
        et = Operator('ET', [])

        self.viewer.on_BT(bt)
        self.viewer.on_BT(bt)
        self.viewer.on_ET(et)
        self.viewer.on_ET(et)

        self.assertEqual(self.viewer.bracket_commands_stack, [])


if __name__ == '__main__':
    unittest.main()
