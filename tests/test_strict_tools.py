"""Strict mode only where it fits: with every tool on, more strict schemas made the API's compiled grammar too large (400)."""
import unittest

from backend.core import agent
from backend.tools import drive_tool

# The two biggest writes: strict on them as well went over the limit in a real run on Dec 19.
NOT_STRICT_WRITES = {"records_update", "calendar_change_event"}
MOST_STRICT = 8


def every_tool():
    return {tool["definition"]["name"]: tool for tool in agent.TOOLS + [drive_tool.DRIVE_SEARCH]}


class StrictModeFits(unittest.TestCase):
    def test_no_read_is_strict_and_every_other_write_is(self):
        for name, tool in every_tool().items():
            with self.subTest(tool=name):
                expected = tool["is_write"] and name not in NOT_STRICT_WRITES
                self.assertEqual(tool["definition"].get("strict", False), expected)

    def test_at_most_eight_strict_tools_even_with_everything_on(self):
        self.assertLessEqual(sum(1 for tool in every_tool().values() if tool["definition"].get("strict")), MOST_STRICT)

    def test_every_tool_is_still_checked_in_code(self):
        for name, tool in every_tool().items():
            with self.subTest(tool=name):
                self.assertIn("input_model", tool)


if __name__ == "__main__":
    unittest.main()
