"""
Tests for HSN auto-suggest module.
"""

import unittest

from core.hsn_suggest import (
    suggest_hsn, list_hsn_master, HSN_MASTER,
)


class TestHSNSuggest(unittest.TestCase):

    def test_suggest_mobile(self):
        result = suggest_hsn("Mobile Phone Samsung")
        self.assertIsNotNone(result["suggested_hsn"])
        self.assertEqual(result["suggested_hsn"], "8517")

    def test_suggest_laptop(self):
        result = suggest_hsn("Dell Laptop")
        self.assertEqual(result["suggested_hsn"], "8471")

    def test_suggest_cement(self):
        result = suggest_hsn("UltraTech Cement")
        self.assertEqual(result["suggested_hsn"], "2523")

    def test_suggest_medicine(self):
        result = suggest_hsn("Paracetamol Tablet")
        self.assertEqual(result["suggested_hsn"], "3004")

    def test_suggest_rice(self):
        result = suggest_hsn("Basmati Rice")
        self.assertEqual(result["suggested_hsn"], "1006")

    def test_suggest_no_match(self):
        result = suggest_hsn("Unknown Product XYZ123")
        self.assertIsNone(result["suggested_hsn"])

    def test_suggest_empty(self):
        result = suggest_hsn("")
        self.assertIsNone(result["suggested_hsn"])

    def test_suggest_none(self):
        result = suggest_hsn(None)
        self.assertIsNone(result["suggested_hsn"])

    def test_confidence_score(self):
        result = suggest_hsn("Mobile Phone")
        self.assertGreater(result["confidence"], 0)

    def test_list_hsn_master(self):
        result = list_hsn_master()
        self.assertGreater(result["total_entries"], 30)
        self.assertEqual(len(result["entries"]), result["total_entries"])

    def test_hsn_master_entries_have_required_fields(self):
        for entry in HSN_MASTER:
            self.assertIn("hsn", entry)
            self.assertIn("description", entry)
            self.assertIn("gst_rate", entry)
            self.assertIn("keywords", entry)

    def test_suggest_steel(self):
        result = suggest_hsn("TMT Steel Rod")
        self.assertEqual(result["suggested_hsn"], "7213")

    def test_suggest_soap(self):
        result = suggest_hsn("Dettol Soap")
        self.assertEqual(result["suggested_hsn"], "3401")

    def test_suggest_returns_gst_rate(self):
        result = suggest_hsn("Mobile")
        self.assertIsNotNone(result["suggested_gst_rate"])
        self.assertEqual(result["suggested_gst_rate"], 18)
