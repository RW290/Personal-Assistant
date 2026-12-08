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

    def test_a_space_or_line_break_around_a_value_is_dropped(self):
        with patch.dict(os.environ, {"ANTHROPIC_KEY": "  pasted-test-value\n"}, clear=True):
            self.assertEqual(config._required("ANTHROPIC_KEY", "ANTHROPIC_API_KEY"), "pasted-test-value")

    def test_the_claude_key_is_read_from_anthropic_key_first(self):
        with patch.dict(
            os.environ, {"ANTHROPIC_KEY": "the-one-in-use", "ANTHROPIC_API_KEY": "an-older-one"}, clear=True
        ):
            self.assertEqual(config._required("ANTHROPIC_KEY", "ANTHROPIC_API_KEY"), "the-one-in-use")


class TheEmbeddingsAddress(unittest.TestCase):
    def test_it_is_openais_own_api_unless_i_name_another(self):
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(config._https_address("OPENAI_BASE_URL", "https://api.openai.com/v1"), "https://api.openai.com/v1")

    def test_a_gateway_address_is_used_as_given_without_its_last_slash(self):
        with patch.dict(os.environ, {"OPENAI_BASE_URL": "https://gateway.example.edu/v1/"}, clear=True):
            self.assertEqual(
                config._https_address("OPENAI_BASE_URL", "https://api.openai.com/v1"), "https://gateway.example.edu/v1"
            )

    def test_an_address_that_is_not_https_is_refused_since_the_key_and_my_memories_go_there(self):
        with patch.dict(os.environ, {"OPENAI_BASE_URL": "http://gateway.example.edu/v1"}, clear=True):
            with self.assertRaisesRegex(RuntimeError, "OPENAI_BASE_URL must start with https://"):
                config._https_address("OPENAI_BASE_URL", "https://api.openai.com/v1")


if __name__ == "__main__":
    unittest.main()
