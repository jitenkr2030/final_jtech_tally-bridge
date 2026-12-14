"""
Tests for voucher locking module.
"""

import os
import unittest
from pathlib import Path

os.environ.setdefault("DATABASE_PATH", "/tmp/jtech_unified.sqlite3")

import config.settings as settings_mod
settings_mod.DATABASE_PATH = Path("/tmp/jtech_unified.sqlite3")

from storage.database import reset_database, get_connection
from core.voucher_locking import (
    ensure_lock_column, lock_voucher, unlock_voucher,
    is_voucher_locked, list_locked_vouchers, lock_period,
    lock_vouchers_batch,
)


class TestVoucherLocking(unittest.TestCase):

    def setUp(self):
        reset_database()
        ensure_lock_column()
        with get_connection() as conn:
            conn.execute("INSERT INTO companies (name) VALUES (?)", ("Test Co",))
            conn.execute(
                """INSERT INTO vouchers
                   (company_id, voucher_type, voucher_number, voucher_date, amount)
                   VALUES (?, ?, ?, ?, ?)""",
                (1, "Sales", "S-001", "20251101", 1000)
            )
            conn.execute(
                """INSERT INTO vouchers
                   (company_id, voucher_type, voucher_number, voucher_date, amount)
                   VALUES (?, ?, ?, ?, ?)""",
                (1, "Sales", "S-002", "20251102", 2000)
            )
            conn.execute(
                "INSERT INTO app_settings (key, value) VALUES ('selected_company_id', '1')"
            )

    def test_lock_unlock_cycle(self):
        self.assertFalse(is_voucher_locked(1))
        self.assertTrue(lock_voucher(1, locked_by="test_user"))
        self.assertTrue(is_voucher_locked(1))
        self.assertTrue(unlock_voucher(1))
        self.assertFalse(is_voucher_locked(1))

    def test_lock_already_locked(self):
        lock_voucher(1)
        # Second lock should return False (already locked)
        self.assertFalse(lock_voucher(1))

    def test_unlock_not_locked(self):
        # Should return False if not locked
        self.assertFalse(unlock_voucher(2))

    def test_lock_nonexistent_voucher(self):
        with self.assertRaises(ValueError):
            lock_voucher(999)

    def test_list_locked_vouchers(self):
        lock_voucher(1)
        locked = list_locked_vouchers(company_id=1)
        self.assertEqual(len(locked), 1)
        self.assertEqual(locked[0]["id"], 1)

    def test_lock_period(self):
        result = lock_period(1, "20251130", locked_by="admin")
        self.assertEqual(result["vouchers_locked"], 2)

    def test_lock_vouchers_batch(self):
        result = lock_vouchers_batch([1, 2], locked_by="batch_user")
        self.assertEqual(len(result["locked"]), 2)

    def test_lock_voucher_sets_timestamp(self):
        lock_voucher(1)
        with get_connection() as conn:
            row = conn.execute(
                "SELECT locked_at FROM vouchers WHERE id = 1"
            ).fetchone()
        self.assertIsNotNone(row["locked_at"])


if __name__ == "__main__":
    unittest.main()
