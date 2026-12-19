"""Strict mode only on writes: with every tool turned on, strict reads made the grammar too large for the API (400)."""
import unittest

from backend.core import agent
from backend.tools import drive_tool


class OnlyWritesAreStrict(unittest.TestCase):
    def test_every_write_is_strict_and_no_read_is(self):
        for tool in agent.TOOLS + [drive_tool.DRIVE_SEARCH]:
            with self.subTest(tool=tool["definition"]["name"]):
                self.assertEqual(tool["definition"].get("strict", False), tool["is_write"])

    def test_at_most_ten_strict_tools_even_with_everything_on(self):
        tools = {tool["definition"]["name"]: tool for tool in agent.TOOLS + [drive_tool.DRIVE_SEARCH]}
        self.assertLessEqual(sum(1 for tool in tools.values() if tool["definition"].get("strict")), 10)

    def test_reads_are_still_checked_in_code(self):
        for tool in agent.TOOLS + [drive_tool.DRIVE_SEARCH]:
            with self.subTest(tool=tool["definition"]["name"]):
                self.assertIn("input_model", tool)


if __name__ == "__main__":
    unittest.main()
