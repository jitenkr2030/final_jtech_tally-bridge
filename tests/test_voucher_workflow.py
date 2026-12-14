"""
Tests for voucher approval workflow module.
"""

import os
import unittest
from pathlib import Path

os.environ.setdefault("DATABASE_PATH", "/tmp/jtech_unified.sqlite3")

import config.settings as settings_mod
settings_mod.DATABASE_PATH = Path("/tmp/jtech_unified.sqlite3")

from storage.database import reset_database, get_connection
from core.voucher_workflow import (
    ensure_approval_columns, set_voucher_status, get_voucher_status,
    list_vouchers_by_status, get_pending_approvals, get_workflow_summary,
    VALID_STATES,
)


class TestVoucherWorkflow(unittest.TestCase):

    def setUp(self):
        reset_database()
        ensure_approval_columns()
        from core.voucher_locking import ensure_lock_column
        ensure_lock_column()
        with get_connection() as conn:
            conn.execute("INSERT INTO companies (name) VALUES (?)", ("Test Co",))
            conn.execute(
                """INSERT INTO vouchers
                   (company_id, voucher_type, voucher_number, voucher_date,
                    amount, approval_status)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (1, "Sales", "S-001", "20251101", 1000, "posted")
            )
            conn.execute(
                """INSERT INTO vouchers
                   (company_id, voucher_type, voucher_number, voucher_date,
                    amount, approval_status)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (1, "Sales", "S-002", "20251102", 2000, "posted")
            )
            conn.execute(
                "INSERT INTO app_settings (key, value) VALUES ('selected_company_id', '1')"
            )

    def test_default_status_is_posted(self):
        status = get_voucher_status(1)
        self.assertEqual(status, "posted")

    def test_valid_transitions(self):
        # posted → can't go to pending directly (posted is final)
        # Let's start from draft by inserting a new voucher
        with get_connection() as conn:
            cur = conn.execute(
                """INSERT INTO vouchers
                   (company_id, voucher_type, voucher_number, voucher_date,
                    amount, approval_status)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (1, "Sales", "S-003", "20251103", 500, "draft")
            )
            vid = cur.lastrowid

        # draft → pending
        result = set_voucher_status(vid, "pending", user="alice")
        self.assertTrue(result["transitioned"])
        self.assertEqual(result["new_status"], "pending")

        # pending → approved
        result = set_voucher_status(vid, "approved", user="bob")
        self.assertTrue(result["transitioned"])
        self.assertEqual(result["new_status"], "approved")

        # approved → posted
        result = set_voucher_status(vid, "posted", user="bob")
        self.assertTrue(result["transitioned"])
        self.assertEqual(result["new_status"], "posted")

    def test_invalid_transition(self):
        with get_connection() as conn:
            cur = conn.execute(
                """INSERT INTO vouchers
                   (company_id, voucher_type, voucher_number, voucher_date,
                    amount, approval_status)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (1, "Sales", "S-004", "20251104", 500, "draft")
            )
            vid = cur.lastrowid

        # draft → approved is INVALID (must go through pending)
        result = set_voucher_status(vid, "approved")
        self.assertFalse(result["transitioned"])
        self.assertIn("Invalid transition", result["error"])

    def test_posted_is_final(self):
        # posted → anything should fail
        result = set_voucher_status(1, "pending")
        self.assertFalse(result["transitioned"])

    def test_rejected_to_draft(self):
        with get_connection() as conn:
            cur = conn.execute(
                """INSERT INTO vouchers
                   (company_id, voucher_type, voucher_number, voucher_date,
                    amount, approval_status)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (1, "Sales", "S-005", "20251105", 500, "rejected")
            )
            vid = cur.lastrowid

        result = set_voucher_status(vid, "draft")
        self.assertTrue(result["transitioned"])

    def test_pending_approvals(self):
        with get_connection() as conn:
            conn.execute(
                """INSERT INTO vouchers
                   (company_id, voucher_type, voucher_number, voucher_date,
                    amount, approval_status)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (1, "Sales", "S-006", "20251106", 500, "pending")
            )

        pending = get_pending_approvals()
        self.assertEqual(len(pending), 1)

    def test_workflow_summary(self):
        summary = get_workflow_summary()
        self.assertIn("by_status", summary)

    def test_valid_states(self):
        self.assertIn("draft", VALID_STATES)
        self.assertIn("pending", VALID_STATES)
        self.assertIn("approved", VALID_STATES)
        self.assertIn("posted", VALID_STATES)
        self.assertIn("rejected", VALID_STATES)

    def test_invalid_status_raises(self):
        with self.assertRaises(ValueError):
            set_voucher_status(1, "invalid_status")

    def test_nonexistent_voucher(self):
        with self.assertRaises(ValueError):
            set_voucher_status(999, "pending")


if __name__ == "__main__":
    unittest.main()
