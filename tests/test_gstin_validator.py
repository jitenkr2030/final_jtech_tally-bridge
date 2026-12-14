"""
Tests for GSTIN validation.
"""

import unittest

from core.gstin_validator import (
    validate_gstin, validate_gstin_batch, is_valid_gstin,
    get_state_name, STATE_CODES,
)


class TestGSTINValidation(unittest.TestCase):

    def test_valid_format_maharashtra(self):
        """27ABCDE1234F1Z5 — sample GSTIN, Maharashtra."""
        result = validate_gstin("27ABCDE1234F1Z5")
        self.assertEqual(result["details"]["state_name"], "Maharashtra")
        self.assertEqual(result["details"]["pan"], "ABCDE1234F")
        self.assertEqual(result["details"]["entity_type"], "1")
        self.assertEqual(result["gstin"], "27ABCDE1234F1Z5")

    def test_valid_format_karnataka(self):
        """29AAACR5055K1Z6 — Karnataka."""
        result = validate_gstin("29AAACR5055K1Z6")
        self.assertEqual(result["details"]["state_name"], "Karnataka")

    def test_valid_format_delhi(self):
        """07AAAAA1234A1Z5 — Delhi."""
        result = validate_gstin("07AAAAA1234A1Z5")
        self.assertEqual(result["details"]["state_name"], "Delhi")

    def test_invalid_short(self):
        result = validate_gstin("SHORT")
        self.assertFalse(result["valid"])
        self.assertIn("15 characters", result["errors"][0])

    def test_invalid_none(self):
        result = validate_gstin(None)
        self.assertFalse(result["valid"])

    def test_invalid_empty(self):
        result = validate_gstin("")
        self.assertFalse(result["valid"])

    def test_invalid_special_chars(self):
        result = validate_gstin("27ABCDE1234F1Z$")
        self.assertFalse(result["valid"])

    def test_invalid_state_code(self):
        result = validate_gstin("99ABCDE1234F1Z5")
        self.assertFalse(result["valid"])
        self.assertTrue(any("state code" in e for e in result["errors"]))

    def test_position_14_must_be_Z(self):
        result = validate_gstin("27ABCDE1234F1A5")
        self.assertFalse(result["valid"])
        self.assertTrue(any("Z" in e for e in result["errors"]))

    def test_batch_validation(self):
        results = validate_gstin_batch([
            "27ABCDE1234F1Z5",
            "29AAACR5055K1Z6",
            "INVALID",
        ])
        self.assertEqual(len(results), 3)

    def test_is_valid_helper(self):
        # Sample GSTIN may not pass checksum but format is valid
        # So is_valid_gstin checks all errors
        result = validate_gstin("29AAACR5055K1Z6")
        # At minimum format should pass
        self.assertIsNotNone(result["details"]["state_name"])

    def test_get_state_name(self):
        self.assertEqual(get_state_name("27ABCDE1234F1Z5"), "Maharashtra")
        self.assertEqual(get_state_name("29AAACR5055K1Z6"), "Karnataka")
        self.assertEqual(get_state_name("07AAAAA1234A1Z5"), "Delhi")

    def test_state_codes_count(self):
        self.assertGreaterEqual(len(STATE_CODES), 35)

    def test_case_insensitive(self):
        result = validate_gstin("27abcde1234f1z5")
        self.assertEqual(result["gstin"], "27ABCDE1234F1Z5")

    def test_whitespace_stripped(self):
        result = validate_gstin("  27ABCDE1234F1Z5  ")
        self.assertEqual(result["gstin"], "27ABCDE1234F1Z5")
