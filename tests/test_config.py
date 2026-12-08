import os
import unittest
from unittest.mock import patch

from backend.core import config


class RequiredEnvironmentTests(unittest.TestCase):
    def test_required_value_uses_canonical_name_first(self):
        with patch.dict(
            os.environ,
            {"ANTHROPIC_API_KEY": "canonical-test-value", "ANTHROPIC_KEY": "alias-test-value"},
            clear=True,
        ):
            self.assertEqual(
                config._required("ANTHROPIC_API_KEY", "ANTHROPIC_KEY"),
                "canonical-test-value",
            )

    def test_required_value_accepts_alias_when_canonical_name_is_missing(self):
        with patch.dict(os.environ, {"ANTHROPIC_KEY": "alias-test-value"}, clear=True):
            self.assertEqual(
                config._required("ANTHROPIC_API_KEY", "ANTHROPIC_KEY"),
                "alias-test-value",
            )

    def test_missing_required_value_names_all_accepted_names(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(
                RuntimeError, "ANTHROPIC_API_KEY or ANTHROPIC_KEY is not set"
            ):
                config._required("ANTHROPIC_API_KEY", "ANTHROPIC_KEY")


if __name__ == "__main__":
    unittest.main()
