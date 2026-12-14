"""
Tests for module permissions.
"""

import os
import unittest
from pathlib import Path

os.environ.setdefault("DATABASE_PATH", "/tmp/jtech_unified.sqlite3")

import config.settings as settings_mod
settings_mod.DATABASE_PATH = Path("/tmp/jtech_unified.sqlite3")

from storage.database import reset_database
from core.module_permissions import (
    grant_permission, revoke_permission, get_user_permissions,
    has_permission, list_users_with_permissions,
    get_permission_matrix, grant_default_permissions,
    MODULES, LEVELS,
)


class TestModulePermissions(unittest.TestCase):

    def setUp(self):
        reset_database()

    def test_grant_and_check(self):
        grant_permission("alice", "reports", "view")
        self.assertTrue(has_permission("alice", "reports", "view"))
        self.assertFalse(has_permission("alice", "reports", "edit"))

    def test_grant_edit_overrides_view(self):
        grant_permission("bob", "vouchers", "view")
        grant_permission("bob", "vouchers", "edit")
        perms = get_user_permissions("bob")
        self.assertEqual(perms["vouchers"], "edit")

    def test_revoke_specific(self):
        grant_permission("charlie", "sync", "edit")
        revoke_permission("charlie", "sync")
        perms = get_user_permissions("charlie")
        # After revoke, defaults to "view" (since no entry = admin in our impl,
        # but actually when there are NO entries at all, defaults to admin)
        # Here there are no entries for charlie → admin for all
        self.assertEqual(perms.get("sync", "admin"), "admin")

    def test_revoke_all(self):
        grant_permission("dave", "reports", "view")
        grant_permission("dave", "vouchers", "edit")
        revoke_permission("dave")
        matrix = get_permission_matrix()
        self.assertNotIn("dave", matrix)

    def test_default_admin_role(self):
        grant_default_permissions("eve", role="admin")
        perms = get_user_permissions("eve")
        for module in MODULES:
            self.assertEqual(perms[module], "admin")

    def test_default_viewer_role(self):
        grant_default_permissions("frank", role="viewer")
        perms = get_user_permissions("frank")
        self.assertEqual(perms["reports"], "view")
        self.assertEqual(perms["sync"], "none")

    def test_default_accountant_role(self):
        grant_default_permissions("grace", role="accountant")
        perms = get_user_permissions("grace")
        self.assertEqual(perms["vouchers"], "edit")
        self.assertEqual(perms["reports"], "edit")

    def test_default_auditor_role(self):
        grant_default_permissions("henry", role="auditor")
        perms = get_user_permissions("henry")
        for module in MODULES:
            self.assertEqual(perms[module], "view")

    def test_invalid_module(self):
        with self.assertRaises(ValueError):
            grant_permission("alice", "nonexistent_module", "view")

    def test_invalid_level(self):
        with self.assertRaises(ValueError):
            grant_permission("alice", "reports", "superuser")

    def test_permission_matrix(self):
        grant_permission("alice", "reports", "view")
        grant_permission("bob", "vouchers", "admin")
        matrix = get_permission_matrix()
        self.assertIn("alice", matrix)
        self.assertIn("bob", matrix)
        self.assertEqual(matrix["alice"]["reports"], "view")
        self.assertEqual(matrix["bob"]["vouchers"], "admin")

    def test_no_permissions_returns_admin(self):
        """User with no explicit permissions gets admin (legacy mode)."""
        perms = get_user_permissions("new_user")
        self.assertEqual(perms["reports"], "admin")

    def test_modules_list(self):
        self.assertIn("sync", MODULES)
        self.assertIn("vouchers", MODULES)
        self.assertIn("reports", MODULES)
        self.assertIn("license", MODULES)

    def test_levels_list(self):
        self.assertIn("none", LEVELS)
        self.assertIn("view", LEVELS)
        self.assertIn("edit", LEVELS)
        self.assertIn("admin", LEVELS)


if __name__ == "__main__":
    unittest.main()
